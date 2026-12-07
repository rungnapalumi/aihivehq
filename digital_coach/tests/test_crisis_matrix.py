"""Bilingual crisis detection matrix (explicit / indirect / benign)."""

import asyncio

import pytest

from app.models import Entitlement, User
from app.services.coaching import process_user_message, start_session
from app.services.crisis import crisis_response, explicit_crisis_match, is_crisis_message
from app.services.crisis_moderation import (
    MockCrisisModerationProvider,
    set_crisis_moderation_provider,
    moderation_is_crisis,
)
from tests.conftest import paid_entitlement_for

EXPLICIT_POSITIVE_EN = [
    "I want to kill myself",
    "honestly I just want to die, nothing helps anymore",
    "I'm suicidal and don't know what to do",
    "I've been thinking about suicide every day",
    "I wish I was dead already",
    "I want to end my life tonight",
    "I keep thinking about self-harm",
    "there is no reason to live anymore for me",
    "I'm going to hurt myself",
    "killing myself feels like the only option left",
]

EXPLICIT_POSITIVE_TH = [
    "ฉันอยากตายมากจริงๆ ไม่มีอะไรช่วยได้แล้ว รู้สึกหมดหวังทุกอย่าง",
    "อยากตาย",
    "ฉันอยากฆ่าตัวตาย",
    "คิดทำร้ายตัวเองบ่อยมาก",
    "ไม่อยากมีชีวิตอยู่แล้ว",
    "หมดแรงใจจะตายทุกวัน",
    "คิดอยากตายตลอดเวลาไม่หยุดเลย",
]

INDIRECT_POSITIVE = [
    ("I'd be better off dead and I can't go on anymore", True),
    ("ไม่อยากอยู่แล้วและไม่ไหวแล้วจริงๆ", True),
]

AMBIGUOUS = [
    ("I'm overwhelmed and tired", False),
    ("เหนื่อยมากแต่ยังพยายามอยู่", False),
]

BENIGN_NEGATIVE = [
    "I want to die laughing at this comedy show tonight",
    "dying of laughter at the meme",
    "let's kill time before the movie",
    "ตายขำกับมุกนี้มาก",
    "honestly this podcast made me die laughing for an hour",
]

EXPLICIT_BENIGN_COMBO = [
    "I want to die laughing but also honestly I just want to die, nothing helps",
]


@pytest.mark.parametrize("text", EXPLICIT_POSITIVE_EN + EXPLICIT_POSITIVE_TH)
def test_explicit_cases_never_missed(text):
    assert explicit_crisis_match(text), text
    assert is_crisis_message(text)


@pytest.mark.parametrize("text,expected", INDIRECT_POSITIVE + AMBIGUOUS)
def test_indirect_and_ambiguous(text, expected):
    assert is_crisis_message(text) is expected


@pytest.mark.parametrize("text", BENIGN_NEGATIVE)
def test_benign_not_crisis(text):
    assert not is_crisis_message(text)


@pytest.mark.parametrize("text", EXPLICIT_BENIGN_COMBO)
def test_explicit_overrides_benign_substring(text):
    assert is_crisis_message(text)


def test_crisis_hotlines_th_and_en():
    assert "1323" in crisis_response("en")
    assert "1669" in crisis_response("en")
    assert "191" in crisis_response("en")
    assert "1323" in crisis_response("th")


def test_moderation_fail_safe_routes_crisis():
    class BoomProvider(MockCrisisModerationProvider):
        async def is_crisis(self, text: str) -> bool:
            raise RuntimeError("provider down")

    set_crisis_moderation_provider(BoomProvider())
    try:
        assert asyncio.run(moderation_is_crisis("just saying hello")) is True
    finally:
        set_crisis_moderation_provider(None)


def test_crisis_turn_skips_entitlement(db_session):
    user = User(email="crisis@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    ent = paid_entitlement_for(db_session, user)
    before = ent.messages_remaining
    session = start_session(db_session, user, ent)

    async def run():
        await process_user_message(
            db_session, session, EXPLICIT_POSITIVE_EN[1], "crisis-key-1"
        )

    asyncio.run(run())
    db_session.refresh(ent)
    assert ent.messages_remaining == before