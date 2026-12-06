from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod

from app.config import settings

logger = logging.getLogger("digital_coach.crisis_moderation")


class CrisisModerationProvider(ABC):
    @abstractmethod
    async def is_crisis(self, text: str, **kwargs) -> bool:
        pass


class MockCrisisModerationProvider(CrisisModerationProvider):
    def __init__(self, flagged: bool = False):
        self.flagged = flagged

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
        keys = (
            "self-harm",
            "self_harm",
            "self-harm/intent",
            "self_harm_intent",
            "self-harm/instructions",
            "self_harm_instructions",
        )
        return any(bool(cats.get(k)) for k in keys)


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


async def moderation_is_crisis(text: str) -> bool:
    provider = get_crisis_moderation_provider()
    timeout = settings.moderation_timeout_seconds
    try:
        result = await asyncio.wait_for(provider.is_crisis(text), timeout=timeout)
        if not isinstance(result, bool):
            raise ValueError("malformed moderation result")
        return result
    except asyncio.TimeoutError:
        logger.warning("crisis moderation timed out")
        return True
    except Exception:
        logger.warning("crisis moderation provider failed")
        return True