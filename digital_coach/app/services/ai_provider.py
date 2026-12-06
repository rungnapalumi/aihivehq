from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.config import settings

GPT4O_MINI_INPUT_PER_M = 0.15
GPT4O_MINI_OUTPUT_PER_M = 0.60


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


class AIProvider(ABC):
    @abstractmethod
    async def coach_reply(self, system_prompt: str, user_message: str, history: list[tuple[str, str]]) -> AIResult:
        pass

    @abstractmethod
    async def coaching_summary(
        self, system_prompt: str, transcript_lines: list[str], goals: str
    ) -> AIResult:
        pass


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
        reply = (
            "Thank you for sharing. What feels most important to explore next?"
            if not user_message.strip().startswith("th:")
            else "ขอบคุณที่แบ่งปัน อะไรที่รู้สึกสำคัญที่สุดสำหรับคุณในตอนนี้?"
        )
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
        pt, ct = 200, min(settings.ai_max_summary_tokens, 350)
        text = (
            '{"key_insights":["progress noted"],"user_goals":[],'
            '"action_plan":["one small step"],"next_steps":["reflect weekly"]}'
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
        from openai import OpenAI

        self.client = OpenAI(api_key=settings.openai_api_key)
        self.model = settings.openai_model

    async def coach_reply(self, system_prompt: str, user_message: str, history: list[tuple[str, str]]) -> AIResult:
        messages = [{"role": "system", "content": system_prompt}]
        for role, content in history[-6:]:
            messages.append({"role": role, "content": content[: settings.ai_max_input_chars]})
        messages.append({"role": "user", "content": user_message[: settings.ai_max_input_chars]})
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=settings.ai_max_reply_tokens,
                temperature=0.7,
            )
        except Exception as exc:  # noqa: BLE001
            raise AIProviderError(str(exc)) from exc
        usage = resp.usage
        pt = usage.prompt_tokens if usage else 0
        ct = usage.completion_tokens if usage else 0
        text = resp.choices[0].message.content or ""
        return AIResult(text=text, model=self.model, prompt_tokens=pt, completion_tokens=ct, estimated_cost_usd=estimate_cost_usd(pt, ct))

    async def coaching_summary(
        self, system_prompt: str, transcript_lines: list[str], goals: str
    ) -> AIResult:
        user_blob = "\n".join(transcript_lines)[- settings.ai_max_input_chars :]
        messages = [
            {"role": "system", "content": system_prompt + " Return JSON with key_insights, user_goals, action_plan, next_steps."},
            {"role": "user", "content": f"Goals: {goals}\nTranscript:\n{user_blob}"},
        ]
        try:
            resp = self.client.chat.completions.create(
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
        return AIResult(text=text, model=self.model, prompt_tokens=pt, completion_tokens=ct, estimated_cost_usd=estimate_cost_usd(pt, ct))


def get_ai_provider() -> AIProvider:
    if settings.is_production():
        if settings.ai_provider != "openai" or not settings.openai_api_key:
            raise RuntimeError("production requires OpenAI provider")
        return OpenAIProvider()
    if settings.ai_provider == "openai" and settings.openai_api_key:
        return OpenAIProvider()
    return MockAIProvider()