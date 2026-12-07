"""
Shared OpenAI Chat Completions helper for Coach, Tutor, Developer, Finance.

Validates model allowlist before building requests; uses max_completion_tokens
and reasoning_effort; falls back to secondary model only on model-unavailable
errors when the remaining session budget can cover it.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger("aihive_openai")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)

# Allowlisted models only (validated BEFORE request construction)
ALLOWED_MODELS = frozenset({"gpt-6-luna", "gpt-6.1-terra"})
DEFAULT_PRIMARY_MODEL = "gpt-6-luna"
DEFAULT_FALLBACK_MODEL = "gpt-6.1-terra"

# Official Standard short-context pricing (USD per 1M tokens).
# Sources: https://developers.openai.com/api/docs/models/gpt-6-luna
#          https://developers.openai.com/api/docs/models/gpt-6.1-terra
#          https://developers.openai.com/api/docs/pricing
MODEL_PRICING_USD_PER_1M = {
    "gpt-6-luna": {"input": 0.10, "output": 0.50},
    "gpt-6.1-terra": {"input": 1.00, "output": 5.00},
}

DEFAULT_FX_THB_PER_USD = 34.0
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_RETRIES = 2  # bounded; no infinite retry
DEFAULT_REASONING_EFFORT = "none"

# Conservative pre-check for whether remaining budget can cover a fallback call
# (approx. 2k in + 1k out on the more expensive model).
FALLBACK_MIN_BUDGET_USD = 0.007

SERVICE_UNAVAILABLE_MESSAGE = (
    "ขออภัย ระบบช่วยเหลือชั่วคราวไม่พร้อมใช้งาน กรุณาลองใหม่อีกครั้ง\n\n"
    "Sorry, the assistant is temporarily unavailable. Please try again."
)


class ModelNotAllowedError(ValueError):
    """Raised when a model is not on the allowlist."""


class ServiceUnavailableError(RuntimeError):
    """Customer-facing failure when the API path cannot complete."""

    def __init__(self, message: str = SERVICE_UNAVAILABLE_MESSAGE, *, reason: str = ""):
        self.user_message = message
        self.reason = reason
        super().__init__(reason or message)


class EmptyResponseError(ServiceUnavailableError):
    """Raised when the model returns empty or incomplete content."""

    def __init__(self, reason: str = "empty_or_incomplete_response"):
        super().__init__(reason=reason)


class FallbackBudgetError(ServiceUnavailableError):
    """Fallback model skipped because remaining session budget is insufficient."""

    def __init__(self, remaining_usd: float, required_usd: float):
        self.remaining_usd = remaining_usd
        self.required_usd = required_usd
        super().__init__(
            reason=f"fallback_blocked_by_cost_cap remaining={remaining_usd:.6f} required={required_usd:.6f}"
        )


@dataclass
class ChatResult:
    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    estimated_cost_thb: float
    fallback_reason: Optional[str] = None
    used_fallback: bool = False


def validate_model(model: str) -> str:
    """Validate model against allowlist BEFORE building the API request."""
    if not model or model not in ALLOWED_MODELS:
        raise ModelNotAllowedError(
            f"Model '{model}' is not allowed. Allowed: {sorted(ALLOWED_MODELS)}"
        )
    return model


def _load_config():
    """
    Load coach config using a single already-imported module when possible.

    Prefer whatever is already in sys.modules so flat `config` (Streamlit /
    coach_ai) and `aihive_coach.config` (tutor/developer/finance) share one
    Config instance when both names appear (DEF-03). Does not rewrite
    sys.modules aliases (avoids breaking package attribute resolution).
    """
    import sys

    for mod_name in ("config", "aihive_coach.config"):
        mod = sys.modules.get(mod_name)
        if mod is not None and hasattr(mod, "config"):
            return mod.config
    try:
        import config as cfg_mod  # type: ignore
        return cfg_mod.config
    except ImportError:
        from aihive_coach.config import config as cfg  # type: ignore
        return cfg


def resolve_models(
    primary: Optional[str] = None,
    fallback: Optional[str] = None,
) -> tuple[str, str]:
    """Resolve and validate primary + fallback from args or config defaults."""
    if primary and fallback:
        return validate_model(primary), validate_model(fallback)
    cfg = _load_config()
    primary_model = validate_model(primary or cfg.OPENAI_MODEL)
    fallback_model = validate_model(fallback or cfg.OPENAI_FALLBACK_MODEL)
    return primary_model, fallback_model


def estimate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Estimate USD cost from the per-model pricing table."""
    pricing = MODEL_PRICING_USD_PER_1M.get(model)
    if pricing is None:
        # Unknown model: refuse to invent pricing; treat as terra (higher) for safety
        pricing = MODEL_PRICING_USD_PER_1M[DEFAULT_FALLBACK_MODEL]
    cost = (
        (prompt_tokens / 1_000_000.0) * pricing["input"]
        + (completion_tokens / 1_000_000.0) * pricing["output"]
    )
    return round(cost, 8)


def estimate_cost_thb(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    fx_rate: float = DEFAULT_FX_THB_PER_USD,
) -> float:
    return round(estimate_cost_usd(model, prompt_tokens, completion_tokens) * fx_rate, 6)


def pricing_table_thb(
    fx_rate: float = DEFAULT_FX_THB_PER_USD,
) -> Dict[str, Dict[str, float]]:
    """Per-model pricing in THB and USD per 1M tokens (for reporting/UI)."""
    table: Dict[str, Dict[str, float]] = {}
    for model, rates in MODEL_PRICING_USD_PER_1M.items():
        table[model] = {
            "input_usd_per_1m": rates["input"],
            "output_usd_per_1m": rates["output"],
            "input_thb_per_1m": round(rates["input"] * fx_rate, 4),
            "output_thb_per_1m": round(rates["output"] * fx_rate, 4),
            "fx_thb_per_usd": fx_rate,
        }
    return table


def build_chat_kwargs(
    *,
    model: str,
    messages: Sequence[Dict[str, str]],
    max_completion_tokens: int,
    temperature: Optional[float] = None,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    """
    Build Chat Completions kwargs for gpt-6 family models.

    - Uses max_completion_tokens (not deprecated max_tokens).
    - Sends temperature only when reasoning_effort is 'none'.
    """
    validate_model(model)
    kwargs: Dict[str, Any] = {
        "model": model,
        "messages": list(messages),
        "max_completion_tokens": max_completion_tokens,
        "reasoning_effort": reasoning_effort,
        "timeout": timeout,
    }
    if reasoning_effort == "none" and temperature is not None:
        kwargs["temperature"] = temperature
    return kwargs


def _is_model_unavailable_error(exc: BaseException) -> bool:
    """
    Detect model-unavailable class errors (safe to try fallback model).

    Status/code gated only — do not classify arbitrary exceptions whose
    message happens to contain phrases like "does not exist" (DEF-06).
    """
    status = getattr(exc, "status_code", None)
    body = getattr(exc, "body", None)
    code = None
    if isinstance(body, dict):
        err = body.get("error") or {}
        if isinstance(err, dict):
            code = err.get("code") or err.get("type")
    message = str(exc).lower()
    code_l = str(code).lower() if code else ""
    markers = (
        "model_not_found",
        "does not exist",
        "model is not available",
        "invalid model",
        "not a valid model",
        "unknown model",
    )
    if code_l == "model_not_found":
        return True
    if code_l in {"invalid_request_error", "invalid_request"} and any(
        m in message for m in markers
    ):
        return True
    if status == 404 and any(m in message for m in markers):
        return True
    return False


def _is_rate_limit_error(exc: BaseException) -> bool:
    status = getattr(exc, "status_code", None)
    if status == 429:
        return True
    name = type(exc).__name__.lower()
    if "ratelimit" in name:
        return True
    return "rate limit" in str(exc).lower() or "429" in str(exc)


def _is_retryable_transient(exc: BaseException) -> bool:
    if _is_rate_limit_error(exc):
        return True
    name = type(exc).__name__.lower()
    if "timeout" in name or "apiConnection" in type(exc).__name__:
        return True
    if "timeout" in name or "connection" in name:
        return True
    status = getattr(exc, "status_code", None)
    return status in {408, 409, 429, 500, 502, 503, 504}


def _log_call(
    *,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: float,
    fallback_reason: Optional[str],
    feature: Optional[str],
) -> None:
    # Never log API keys or message content — numbers and model id only.
    logger.info(
        "openai_call feature=%s model=%s prompt_tokens=%d completion_tokens=%d "
        "estimated_cost_usd=%.8f fallback_reason=%s",
        feature or "-",
        model,
        prompt_tokens,
        completion_tokens,
        cost_usd,
        fallback_reason or "-",
    )


def _extract_content(response: Any) -> str:
    if response is None or not getattr(response, "choices", None):
        raise EmptyResponseError("no_choices")
    choice = response.choices[0]
    finish = getattr(choice, "finish_reason", None)
    message = getattr(choice, "message", None)
    content = getattr(message, "content", None) if message is not None else None
    if content is None or not str(content).strip():
        raise EmptyResponseError(f"empty_content finish_reason={finish}")
    text = str(content).strip()
    if finish == "length" and len(text) < 2:
        raise EmptyResponseError("incomplete_truncated_length")
    return text


def _as_int(value: Any, default: int = 0) -> int:
    """Coerce token counts safely (Mocks / missing attrs -> default)."""
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _single_attempt(
    client: Any,
    kwargs: Dict[str, Any],
) -> ChatResult:
    response = client.chat.completions.create(**kwargs)
    content = _extract_content(response)
    usage = getattr(response, "usage", None)
    prompt_tokens = _as_int(getattr(usage, "prompt_tokens", 0), 0)
    completion_tokens = _as_int(getattr(usage, "completion_tokens", 0), 0)
    total_tokens = _as_int(
        getattr(usage, "total_tokens", None),
        prompt_tokens + completion_tokens,
    )
    model = kwargs["model"]
    cost_usd = estimate_cost_usd(model, prompt_tokens, completion_tokens)
    cost_thb = round(cost_usd * DEFAULT_FX_THB_PER_USD, 6)
    return ChatResult(
        content=content,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=cost_usd,
        estimated_cost_thb=cost_thb,
    )


def _call_with_retries(
    client: Any,
    kwargs: Dict[str, Any],
    *,
    max_retries: int,
) -> ChatResult:
    """Bounded retries for transient/rate-limit errors only."""
    attempts = max_retries + 1
    last_exc: Optional[BaseException] = None
    for attempt in range(attempts):
        try:
            return _single_attempt(client, kwargs)
        except EmptyResponseError:
            raise
        except Exception as exc:  # noqa: BLE001 — classified below
            last_exc = exc
            if _is_model_unavailable_error(exc):
                raise
            if not _is_retryable_transient(exc) or attempt >= max_retries:
                raise
            # Bounded backoff (0.25s, 0.5s, ...) — no infinite retry
            time.sleep(min(0.25 * (2 ** attempt), 2.0))
    assert last_exc is not None
    raise last_exc


def chat_completion(
    client: Any,
    messages: List[Dict[str, str]],
    *,
    max_completion_tokens: int,
    temperature: Optional[float] = None,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_retries: int = DEFAULT_MAX_RETRIES,
    primary_model: Optional[str] = None,
    fallback_model: Optional[str] = None,
    remaining_budget_usd: Optional[float] = None,
    feature: Optional[str] = None,
    fx_rate: float = DEFAULT_FX_THB_PER_USD,
) -> ChatResult:
    """
    Execute a Chat Completions call with allowlist validation, bounded retries,
    and optional fallback to the secondary model on model-unavailable errors.
    """
    if client is None:
        raise ServiceUnavailableError(reason="openai_client_missing")

    primary, fallback = resolve_models(primary_model, fallback_model)

    # Validate BEFORE building the request
    kwargs = build_chat_kwargs(
        model=primary,
        messages=messages,
        max_completion_tokens=max_completion_tokens,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
        timeout=timeout,
    )

    fallback_reason: Optional[str] = None
    try:
        result = _call_with_retries(client, kwargs, max_retries=max_retries)
    except EmptyResponseError as exc:
        _log_call(
            model=primary,
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=0.0,
            fallback_reason=str(exc.reason),
            feature=feature,
        )
        raise ServiceUnavailableError(reason=exc.reason) from exc
    except Exception as exc:  # noqa: BLE001
        if not _is_model_unavailable_error(exc):
            _log_call(
                model=primary,
                prompt_tokens=0,
                completion_tokens=0,
                cost_usd=0.0,
                fallback_reason=f"api_error:{type(exc).__name__}",
                feature=feature,
            )
            raise ServiceUnavailableError(reason=f"api_error:{type(exc).__name__}") from exc

        fallback_reason = f"model_unavailable:{primary}:{type(exc).__name__}"
        logger.info(
            "openai_fallback_trigger feature=%s primary=%s reason=%s",
            feature or "-",
            primary,
            fallback_reason,
        )

        if remaining_budget_usd is None:
            # Callers must pass a session remaining budget so terra is never uncapped
            _log_call(
                model=primary,
                prompt_tokens=0,
                completion_tokens=0,
                cost_usd=0.0,
                fallback_reason="cost_cap_missing_remaining_budget",
                feature=feature,
            )
            raise FallbackBudgetError(0.0, FALLBACK_MIN_BUDGET_USD) from exc

        if remaining_budget_usd < FALLBACK_MIN_BUDGET_USD:
            _log_call(
                model=primary,
                prompt_tokens=0,
                completion_tokens=0,
                cost_usd=0.0,
                fallback_reason=f"cost_cap_blocks_fallback remaining={remaining_budget_usd:.6f}",
                feature=feature,
            )
            raise FallbackBudgetError(remaining_budget_usd, FALLBACK_MIN_BUDGET_USD) from exc

        if fallback == primary:
            raise ServiceUnavailableError(reason=fallback_reason) from exc

        logger.info(
            "openai_fallback_allowed feature=%s primary=%s fallback=%s "
            "cost_cap_allowed=true remaining_budget_usd=%.6f",
            feature or "-",
            primary,
            fallback,
            remaining_budget_usd,
        )

        fb_kwargs = build_chat_kwargs(
            model=fallback,
            messages=messages,
            max_completion_tokens=max_completion_tokens,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            timeout=timeout,
        )
        try:
            result = _call_with_retries(client, fb_kwargs, max_retries=max_retries)
            result.used_fallback = True
            result.fallback_reason = fallback_reason
        except Exception as fb_exc:  # noqa: BLE001
            _log_call(
                model=fallback,
                prompt_tokens=0,
                completion_tokens=0,
                cost_usd=0.0,
                fallback_reason=f"fallback_failed:{type(fb_exc).__name__}",
                feature=feature,
            )
            raise ServiceUnavailableError(
                reason=f"fallback_failed:{type(fb_exc).__name__}"
            ) from fb_exc

    # Recompute THB with caller FX if needed
    result.estimated_cost_thb = round(result.estimated_cost_usd * fx_rate, 6)
    _log_call(
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        cost_usd=result.estimated_cost_usd,
        fallback_reason=result.fallback_reason,
        feature=feature,
    )
    return result
