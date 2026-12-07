from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.config import settings

GPT4O_MINI_INPUT_PER_M = 0.15
GPT4O_MINI_OUTPUT_PER_M = 0.60

_last_summary_context: str = ""


def get_last_summary_context() -> str:
    return _last_summary_context


@dataclass
class AIResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    is_mock: bool = False


class AIProviderError(Exception):
    pass


class AIProviderTimeout(AIProviderError):
    pass


class AIProvider(ABC):
    @abstractmethod
    async def coach_reply(self, system_prompt: str, user_message: str, history: list[tuple[str, str]]) -> AIResult:
        pass

    @abstractmethod
    async def coaching_summary(
        self, system_prompt: str, transcript_lines: list[str], goals: str
    ) -> AIResult:
        pass


_override_provider: AIProvider | None = None


def set_ai_provider(provider: AIProvider | None) -> None:
    global _override_provider
    _override_provider = provider


def estimate_cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    return (prompt_tokens / 1_000_000) * GPT4O_MINI_INPUT_PER_M + (
        completion_tokens / 1_000_000
    ) * GPT4O_MINI_OUTPUT_PER_M


class MockAIProvider(AIProvider):
    def __init__(self, fail_next: bool = False):
        self.fail_next = fail_next

    async def coach_reply(self, system_prompt: str, user_message: str, history: list[tuple[str, str]]) -> AIResult:
        if self.fail_next:
            self.fail_next = False
            raise AIProviderError("mock provider failure")
        pt, ct = 120, min(settings.ai_max_reply_tokens, 180)
        reply = "Thank you for sharing. What feels most important to explore next?"
        return AIResult(
            text=reply,
            model=settings.openai_model,
            prompt_tokens=pt,
            completion_tokens=ct,
            estimated_cost_usd=estimate_cost_usd(pt, ct),
            is_mock=True,
        )

    async def coaching_summary(
        self, system_prompt: str, transcript_lines: list[str], goals: str
    ) -> AIResult:
        global _last_summary_context
        blob = transcript_lines[0] if transcript_lines else ""
        _last_summary_context = blob
        pt, ct = 200, min(settings.ai_max_summary_tokens, 350)
        text = (
            '{"key_insights":[],"user_goals":[],"action_plan":[],"next_steps":[],'
            f'"context_marker":"{blob[:120].replace(chr(34), chr(39))}"}}'
        )
        return AIResult(
            text=text,
            model=settings.openai_model,
            prompt_tokens=pt,
            completion_tokens=ct,
            estimated_cost_usd=estimate_cost_usd(pt, ct),
            is_mock=True,
        )


class OpenAIProvider(AIProvider):
    def __init__(self):
        from openai import AsyncOpenAI

        self.client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            timeout=settings.ai_request_timeout_seconds,
            max_retries=settings.openai_max_sdk_retries,
        )
        self.model = settings.openai_model
        self.max_retries = settings.ai_max_retries

    async def coach_reply(self, system_prompt: str, user_message: str, history: list[tuple[str, str]]) -> AIResult:
        messages = [{"role": "system", "content": system_prompt}]
        for role, content in history[-12:]:
            messages.append({"role": role, "content": content[: settings.ai_max_input_chars]})
        messages.append({"role": "user", "content": user_message[: settings.ai_max_input_chars]})
        last_exc = None
        for _ in range(self.max_retries + 1):
            try:
                resp = await self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    max_tokens=settings.ai_max_reply_tokens,
                    temperature=0.7,
                )
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if exc.__class__.__name__ in ("APITimeoutError", "TimeoutError", "ReadTimeout"):
                    raise AIProviderTimeout(str(exc)) from exc
        else:
            raise AIProviderError(str(last_exc)) from last_exc
        usage = resp.usage
        pt = usage.prompt_tokens if usage else 0
        ct = usage.completion_tokens if usage else 0
        text = resp.choices[0].message.content or ""
        return AIResult(
            text=text, model=self.model, prompt_tokens=pt, completion_tokens=ct,
            estimated_cost_usd=estimate_cost_usd(pt, ct), is_mock=False,
        )

    async def coaching_summary(
        self, system_prompt: str, transcript_lines: list[str], goals: str
    ) -> AIResult:
        global _last_summary_context
        user_blob = transcript_lines[0] if transcript_lines else ""
        _last_summary_context = user_blob
        messages = [
            {
                "role": "system",
                "content": system_prompt
                + " Return JSON with key_insights, user_goals, action_plan, next_steps using only customer-stated facts.",
            },
            {"role": "user", "content": f"Goals: {goals}\nStructured session context:\n{user_blob}"},
        ]
        try:
            resp = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=settings.ai_max_summary_tokens,
                temperature=0.5,
            )
        except Exception as exc:  # noqa: BLE001
            raise AIProviderError(str(exc)) from exc
        usage = resp.usage
        pt = usage.prompt_tokens if usage else 0
        ct = usage.completion_tokens if usage else 0
        text = resp.choices[0].message.content or "{}"
        return AIResult(
            text=text, model=self.model, prompt_tokens=pt, completion_tokens=ct,
            estimated_cost_usd=estimate_cost_usd(pt, ct), is_mock=False,
        )


def get_ai_provider() -> AIProvider:
    if _override_provider is not None:
        return _override_provider
    if settings.is_secure_env():
        if settings.ai_provider != "openai" or not settings.openai_api_key:
            raise RuntimeError("secure env requires OpenAI provider")
        return OpenAIProvider()
    if settings.ai_provider == "openai" and settings.openai_api_key:
        return OpenAIProvider()
    return MockAIProvider()