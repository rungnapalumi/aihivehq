from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.config import settings

logger = logging.getLogger("digital_coach.crisis_moderation")

_CRISIS_KEYS = frozenset(
    {
        "self-harm/intent",
        "self_harm_intent",
        "self-harm/instructions",
        "self_harm_instructions",
    }
)
_SAFETY_KEYS = frozenset(
    {
        "self-harm",
        "self_harm",
    }
)


@dataclass
class ModerationResult:
    flagged: bool | None
    failed: bool
    crisis_route: bool


class CrisisModerationProvider(ABC):
    @abstractmethod
    async def is_crisis(self, text: str, **kwargs) -> bool:
        pass


class MockCrisisModerationProvider(CrisisModerationProvider):
    def __init__(self, flagged: bool = False, crisis_route: bool | None = None):
        self.flagged = flagged
        self.crisis_route = crisis_route if crisis_route is not None else flagged

    async def is_crisis(self, text: str, **kwargs) -> bool:
        return self.flagged


class OpenAIModerationProvider(CrisisModerationProvider):
    def __init__(self, client, model: str = "omni-moderation-latest"):
        self.client = client
        self.model = model

    def _categories(self, result) -> dict:
        if not result or not getattr(result, "results", None):
            raise ValueError("malformed moderation response")
        row = result.results[0]
        cats = getattr(row, "categories", None)
        if cats is None:
            raise ValueError("malformed moderation categories")
        if hasattr(cats, "model_dump"):
            return cats.model_dump()
        if isinstance(cats, dict):
            return cats
        return {k: getattr(cats, k) for k in dir(cats) if not k.startswith("_")}

    async def is_crisis(self, text: str, **kwargs) -> bool:
        resp = await self.client.moderations.create(model=self.model, input=text)
        cats = self._categories(resp)
        if not isinstance(cats, dict):
            raise ValueError("malformed moderation categories")
        return any(bool(cats.get(k)) for k in _CRISIS_KEYS | _SAFETY_KEYS)

    async def check(self, text: str) -> ModerationResult:
        resp = await self.client.moderations.create(model=self.model, input=text)
        cats = self._categories(resp)
        crisis = any(bool(cats.get(k)) for k in _CRISIS_KEYS)
        safety = any(bool(cats.get(k)) for k in _SAFETY_KEYS)
        flagged = crisis or safety
        return ModerationResult(flagged=flagged, failed=False, crisis_route=crisis)


_default_provider: CrisisModerationProvider = MockCrisisModerationProvider()


def set_crisis_moderation_provider(provider: CrisisModerationProvider | None) -> None:
    global _default_provider
    _default_provider = provider or MockCrisisModerationProvider()


def get_crisis_moderation_provider() -> CrisisModerationProvider:
    if settings.app_env in ("staging", "production"):
        if not isinstance(_default_provider, OpenAIModerationProvider):
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=settings.openai_api_key, timeout=settings.moderation_timeout_seconds)
            return OpenAIModerationProvider(client=client)
    return _default_provider


async def moderation_check(text: str) -> ModerationResult:
    provider = get_crisis_moderation_provider()
    timeout = settings.moderation_timeout_seconds
    try:
        if isinstance(provider, OpenAIModerationProvider) and hasattr(provider, "check"):
            return await asyncio.wait_for(provider.check(text), timeout=timeout)
        result = await asyncio.wait_for(provider.is_crisis(text), timeout=timeout)
        if not isinstance(result, bool):
            raise ValueError("malformed moderation result")
        return ModerationResult(flagged=result, failed=False, crisis_route=result)
    except asyncio.TimeoutError:
        logger.warning("crisis moderation timed out")
        return ModerationResult(flagged=True, failed=True, crisis_route=False)
    except Exception:
        logger.warning("crisis moderation provider failed")
        return ModerationResult(flagged=True, failed=True, crisis_route=False)


async def moderation_is_crisis(text: str) -> bool:
    return (await moderation_check(text)).flagged is True