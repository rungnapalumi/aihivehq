from abc import ABC, abstractmethod
import logging

logger = logging.getLogger("digital_coach.crisis_moderation")


class CrisisModerationProvider(ABC):
    @abstractmethod
    async def is_crisis(self, text: str) -> bool:
        pass


class MockCrisisModerationProvider(CrisisModerationProvider):
    def __init__(self, flagged: bool = False):
        self.flagged = flagged

    async def is_crisis(self, text: str) -> bool:
        return self.flagged


_default_provider: CrisisModerationProvider = MockCrisisModerationProvider()


def set_crisis_moderation_provider(provider: CrisisModerationProvider | None) -> None:
    global _default_provider
    _default_provider = provider or MockCrisisModerationProvider()


async def moderation_is_crisis(text: str) -> bool:
    try:
        return await _default_provider.is_crisis(text)
    except Exception:
        logger.exception("crisis moderation provider failed; fail-safe route to crisis")
        return True