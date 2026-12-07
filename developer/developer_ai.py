"""
AIHive Developer Agent — AI logic
Real OpenAI (gpt-6-luna / gpt-6.1-terra) when a key is present; scripted demo otherwise.
Includes per-call estimated cost logging (numbers only) and helpers for a
per-session cost guard. API failures return transparent errors (no silent demo).
"""
import json
import logging
import re
import sys
import os
from typing import Optional, Tuple, List

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aihive_coach.config import config
from aihive_coach.openai_helper import (
    chat_completion,
    estimate_cost_usd,
    ServiceUnavailableError,
    SERVICE_UNAVAILABLE_MESSAGE,
)
from developer.models import (
    CodeReviewResult,
    ReviewIssue,
    DebugResult,
    ArchitectureResult,
)

# Default per-session spend ceiling (USD). UI/tests can override. Do not raise.
DEFAULT_SESSION_COST_LIMIT_USD = 0.05

logger = logging.getLogger("developer_ai")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


DEMO_LABEL = "Demo mode – scripted, not AI"


class CostGuardExceeded(Exception):
    """Raised when a session would exceed its estimated cost limit."""

    def __init__(self, session_cost: float, limit: float):
        self.session_cost = session_cost
        self.limit = limit
        super().__init__(
            f"Session cost guard exceeded: {session_cost:.6f} >= {limit:.6f}"
        )


class DeveloperAI:
    """Code review, debugging, and architecture guidance."""

    def __init__(self):
        self.is_demo = config.is_demo_mode()
        self.client = None
        if not self.is_demo:
            try:
                import openai
                self.client = openai.OpenAI(api_key=config.OPENAI_API_KEY)
            except Exception:
                self.client = None

    # ------------------------------------------------------------------
    # Cost helpers
    # ------------------------------------------------------------------
    @staticmethod
    def estimate_cost(
        prompt_tokens: int,
        completion_tokens: int,
        model: Optional[str] = None,
    ) -> float:
        """Estimate USD cost from shared per-model pricing table."""
        return estimate_cost_usd(
            model or config.OPENAI_MODEL,
            prompt_tokens,
            completion_tokens,
        )

    @staticmethod
    def log_estimated_cost(
        prompt_tokens: int,
        completion_tokens: int,
        estimated_cost_usd: float,
        feature: str,
        model: Optional[str] = None,
        fallback_reason: Optional[str] = None,
    ) -> None:
        """Log numeric cost fields only — never keys, prompts, or code."""
        if not config.LOG_API_USAGE:
            return
        logger.info(
            "developer_cost feature=%s model=%s prompt_tokens=%d completion_tokens=%d "
            "estimated_cost_usd=%.8f fallback_reason=%s",
            feature,
            model or config.OPENAI_MODEL,
            prompt_tokens,
            completion_tokens,
            estimated_cost_usd,
            fallback_reason or "-",
        )

    @staticmethod
    def check_cost_guard(
        session_cost_usd: float,
        limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> None:
        """Raise CostGuardExceeded if the session has hit its spend limit."""
        if session_cost_usd >= limit_usd:
            raise CostGuardExceeded(session_cost_usd, limit_usd)

    # ------------------------------------------------------------------
    # Public feature APIs
    # ------------------------------------------------------------------
    def review_code(
        self,
        code: str,
        language: str,
        session_cost_usd: float = 0.0,
        cost_limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> CodeReviewResult:
        self.check_cost_guard(session_cost_usd, cost_limit_usd)
        if self.is_demo:
            return self._demo_review(code, language)
        if not self.client:
            return self._unavailable_review()
        remaining = max(0.0, cost_limit_usd - session_cost_usd)
        return self._ai_review(code, language, remaining_budget_usd=remaining)

    def debug_help(
        self,
        error_text: str,
        code: str,
        language: str = "python",
        session_cost_usd: float = 0.0,
        cost_limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> DebugResult:
        self.check_cost_guard(session_cost_usd, cost_limit_usd)
        if self.is_demo:
            return self._demo_debug(error_text, code, language)
        if not self.client:
            return self._unavailable_debug()
        remaining = max(0.0, cost_limit_usd - session_cost_usd)
        return self._ai_debug(
            error_text, code, language, remaining_budget_usd=remaining
        )

    def architecture_help(
        self,
        requirements: str,
        session_cost_usd: float = 0.0,
        cost_limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> ArchitectureResult:
        self.check_cost_guard(session_cost_usd, cost_limit_usd)
        if self.is_demo:
            return self._demo_architecture(requirements)
        if not self.client:
            return self._unavailable_architecture()
        remaining = max(0.0, cost_limit_usd - session_cost_usd)
        return self._ai_architecture(
            requirements, remaining_budget_usd=remaining
        )

    # ------------------------------------------------------------------
    # OpenAI calls
    # ------------------------------------------------------------------
    def _chat(
        self,
        system: str,
        user: str,
        feature: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> Tuple[str, float]:
        if not self.client:
            raise ServiceUnavailableError(reason="openai_client_missing")
        result = chat_completion(
            self.client,
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_completion_tokens=min(config.MAX_TOKENS, 1500),
            temperature=0.3,
            reasoning_effort=config.OPENAI_REASONING_EFFORT,
            timeout=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
            remaining_budget_usd=remaining_budget_usd,
            feature=feature,
            fx_rate=config.FX_THB_PER_USD,
        )
        self.log_estimated_cost(
            result.prompt_tokens,
            result.completion_tokens,
            result.estimated_cost_usd,
            feature,
            model=result.model,
            fallback_reason=result.fallback_reason,
        )
        return result.content, result.estimated_cost_usd

    def _unavailable_review(self) -> CodeReviewResult:
        return CodeReviewResult(
            issues=[],
            summary=SERVICE_UNAVAILABLE_MESSAGE,
            is_demo=False,
            estimated_cost_usd=0.0,
        )

    def _unavailable_debug(self) -> DebugResult:
        return DebugResult(
            likely_cause=SERVICE_UNAVAILABLE_MESSAGE,
            verification_steps=["Please try again in a moment."],
            suggested_fix="",
            is_demo=False,
            estimated_cost_usd=0.0,
        )

    def _unavailable_architecture(self) -> ArchitectureResult:
        return ArchitectureResult(
            components=[],
            data_approach=SERVICE_UNAVAILABLE_MESSAGE,
            hosting_options=[],
            trade_offs="",
            is_demo=False,
            estimated_cost_usd=0.0,
        )

    def _ai_review(
        self,
        code: str,
        language: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> CodeReviewResult:
        system = (
            "You are AIHive Developer Agent. Review the pasted code for bugs, "
            "security issues, and readability. Respond ONLY with valid JSON:\n"
            '{"summary":"...","issues":[{"severity":"high|medium|low",'
            '"category":"bug|security|readability","description":"...",'
            '"suggested_fix":"..."}]}'
        )
        user = f"Language: {language}\n\n```{language}\n{code}\n```"
        try:
            text, cost = self._chat(
                system, user, "code_review", remaining_budget_usd=remaining_budget_usd
            )
            data = self._parse_json(text)
            issues = [
                ReviewIssue(
                    severity=i.get("severity", "medium"),
                    category=i.get("category", "bug"),
                    description=i.get("description", ""),
                    suggested_fix=i.get("suggested_fix", ""),
                )
                for i in data.get("issues", [])
                if isinstance(i, dict)
            ]
            return CodeReviewResult(
                issues=issues,
                summary=data.get("summary", text[:500]),
                is_demo=False,
                estimated_cost_usd=cost,
            )
        except ServiceUnavailableError:
            return self._unavailable_review()
        except Exception:
            return self._unavailable_review()

    def _ai_debug(
        self,
        error_text: str,
        code: str,
        language: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> DebugResult:
        system = (
            "You are AIHive Developer Agent. Diagnose the error. Respond ONLY "
            "with valid JSON:\n"
            '{"likely_cause":"...","verification_steps":["..."],'
            '"suggested_fix":"..."}'
        )
        user = (
            f"Language: {language}\n\nError / stack trace:\n{error_text}\n\n"
            f"Code:\n```{language}\n{code}\n```"
        )
        try:
            text, cost = self._chat(
                system, user, "debugging", remaining_budget_usd=remaining_budget_usd
            )
            data = self._parse_json(text)
            steps = data.get("verification_steps") or []
            if isinstance(steps, str):
                steps = [steps]
            return DebugResult(
                likely_cause=data.get("likely_cause", text[:400]),
                verification_steps=[str(s) for s in steps],
                suggested_fix=data.get("suggested_fix", ""),
                is_demo=False,
                estimated_cost_usd=cost,
            )
        except ServiceUnavailableError:
            return self._unavailable_debug()
        except Exception:
            return self._unavailable_debug()

    def _ai_architecture(
        self,
        requirements: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> ArchitectureResult:
        system = (
            "You are AIHive Developer Agent. Suggest a simple architecture. "
            "Never present paid services as required; mention cost implications "
            "neutrally. Free or self-hosted options must be included. "
            "Respond ONLY with valid JSON:\n"
            '{"components":["..."],"data_approach":"...","hosting_options":["..."],'
            '"trade_offs":"..."}'
        )
        user = f"App idea / requirements:\n{requirements}"
        try:
            text, cost = self._chat(
                system, user, "architecture", remaining_budget_usd=remaining_budget_usd
            )
            data = self._parse_json(text)
            components = data.get("components") or []
            hosting = data.get("hosting_options") or []
            if isinstance(components, str):
                components = [components]
            if isinstance(hosting, str):
                hosting = [hosting]
            return ArchitectureResult(
                components=[str(c) for c in components],
                data_approach=data.get("data_approach", ""),
                hosting_options=[str(h) for h in hosting],
                trade_offs=data.get("trade_offs", ""),
                is_demo=False,
                estimated_cost_usd=cost,
            )
        except ServiceUnavailableError:
            return self._unavailable_architecture()
        except Exception:
            return self._unavailable_architecture()

    @staticmethod
    def _parse_json(text: str) -> dict:
        """Extract a JSON object from model output (tolerates fences)."""
        text = text.strip()
        fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if fence:
            text = fence.group(1)
        else:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                text = text[start : end + 1]
        return json.loads(text)

    # ------------------------------------------------------------------
    # Demo (scripted) responses
    # ------------------------------------------------------------------
    def _demo_review(self, code: str, language: str) -> CodeReviewResult:
        issues: List[ReviewIssue] = []
        lowered = code.lower()

        if "eval(" in lowered or "exec(" in lowered:
            issues.append(
                ReviewIssue(
                    severity="high",
                    category="security",
                    description="Use of eval/exec can execute untrusted input.",
                    suggested_fix="Avoid eval/exec; use ast.literal_eval or explicit parsers.",
                )
            )
        if "password" in lowered and ("=" in code) and (
            '"' in code or "'" in code
        ):
            issues.append(
                ReviewIssue(
                    severity="high",
                    category="security",
                    description="Possible hard-coded credential in source.",
                    suggested_fix="Load secrets from environment variables, never commit them.",
                )
            )
        if "except:" in code or "except Exception:" in code:
            issues.append(
                ReviewIssue(
                    severity="medium",
                    category="bug",
                    description="Broad exception handling may hide real failures.",
                    suggested_fix="Catch specific exception types and log or re-raise thoughtfully.",
                )
            )
        if len(code.strip().splitlines()) > 40:
            issues.append(
                ReviewIssue(
                    severity="low",
                    category="readability",
                    description="Long block — consider splitting into smaller functions.",
                    suggested_fix="Extract helpers with clear names; keep each function focused.",
                )
            )
        if not issues:
            issues.append(
                ReviewIssue(
                    severity="low",
                    category="readability",
                    description=f"No obvious scripted issues found in this {language} snippet.",
                    suggested_fix="Add a short docstring and a couple of focused unit tests.",
                )
            )

        summary = (
            f"{DEMO_LABEL}. Scripted review for {language}: "
            f"{len(issues)} issue(s) flagged from heuristics."
        )
        return CodeReviewResult(
            issues=issues, summary=summary, is_demo=True, estimated_cost_usd=0.0
        )

    def _demo_debug(
        self, error_text: str, code: str, language: str
    ) -> DebugResult:
        err = error_text.lower()
        if "keyerror" in err:
            cause = "A dictionary key is missing — lookup used a key that is not present."
            steps = [
                "Print the dict keys just before the failing line.",
                "Confirm the upstream code that should populate the key ran.",
                "Use .get(key, default) if the key is optional.",
            ]
            fix = "Guard the lookup: value = data.get('key') or raise a clearer error."
        elif "typeerror" in err or "noneType" in err.lower() or "nonetype" in err:
            cause = "A value is None (or the wrong type) where a usable object was expected."
            steps = [
                "Find which variable is None at the crash site.",
                "Trace where it should have been assigned.",
                "Add an early guard/assert with a clear message.",
            ]
            fix = "Check for None before use, or ensure the producer always returns a value."
        elif "syntaxerror" in err:
            cause = "The interpreter hit invalid syntax (often a missing parenthesis or colon)."
            steps = [
                "Open the file/line named in the traceback.",
                "Check brackets, quotes, and indentation around that line.",
            ]
            fix = "Fix the syntax at the reported line, then re-run."
        elif "modulenotfound" in err or "no module named" in err:
            cause = "Python cannot import a package — it is not installed in this environment."
            steps = [
                "Confirm the import name matches the package name.",
                "Run `pip show <package>` in the same environment as the app.",
            ]
            fix = "Install the missing package into the active virtualenv, then retry."
        else:
            cause = (
                "Scripted diagnosis: the stack trace points to a runtime failure "
                "in the pasted code path (exact cause needs the real traceback context)."
            )
            steps = [
                "Reproduce with the smallest snippet that still fails.",
                "Read the last frame of the stack — file, line, and exception type.",
                "Print or log intermediate values leading into that line.",
            ]
            fix = (
                "Address the exception type named in the traceback; add a regression test "
                "once fixed."
            )

        cause = f"{DEMO_LABEL}. {cause}"
        return DebugResult(
            likely_cause=cause,
            verification_steps=steps,
            suggested_fix=fix,
            is_demo=True,
            estimated_cost_usd=0.0,
        )

    def _demo_architecture(self, requirements: str) -> ArchitectureResult:
        req = requirements.lower()
        components = [
            "Web UI (e.g. Streamlit or a simple static frontend)",
            "Application logic layer (Python modules)",
            "Local data store (SQLite file) for MVP persistence",
        ]
        if "api" in req or "mobile" in req:
            components.append("Thin HTTP API (optional later; not required for MVP)")
        if "queue" in req or "job" in req or "background" in req:
            components.append("Optional background worker for async jobs")

        data_approach = (
            "Start with SQLite (zero ops cost). Migrate to managed Postgres later "
            "if concurrency or multi-instance hosting requires it — that move is optional."
        )
        hosting_options = [
            "Local machine / laptop for development (free)",
            "Single free-tier web host if available (limits apply; may sleep when idle)",
            "Paid small instance later if you need always-on uptime (optional, not required)",
        ]
        trade_offs = (
            f"{DEMO_LABEL}. Simple single-process apps are cheap and easy to reason about, "
            "but do not scale horizontally without shared storage. Free tiers often sleep "
            "after inactivity and use ephemeral disks — fine for demos, not for durable "
            "customer data. Paid hosting is a cost trade-off for uptime, not a requirement."
        )
        return ArchitectureResult(
            components=components,
            data_approach=data_approach,
            hosting_options=hosting_options,
            trade_offs=trade_offs,
            is_demo=True,
            estimated_cost_usd=0.0,
        )


# Module-level singleton (re-created in tests as needed)
developer_ai = DeveloperAI()
