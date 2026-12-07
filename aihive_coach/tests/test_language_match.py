"""Offline tests: Coach replies follow the latest user-message language."""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
COACH_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(COACH_DIR))

from language_match import contains_thai, reply_language_instruction  # noqa: E402
from coach_ai import CoachAI  # noqa: E402
from models import CoachingSession  # noqa: E402


def test_contains_thai_detection():
    assert contains_thai("อยากเพิ่มประสิทธิภาพ")
    assert not contains_thai("I want to improve my focus")
    assert contains_thai("Hello ครับ")


def test_reply_language_instruction_english():
    text = reply_language_instruction("I want to set a career goal")
    assert "English" in text
    assert "Thai" in text  # mentions not to use Thai


def test_reply_language_instruction_thai():
    text = reply_language_instruction("อยากตั้งเป้าหมายการทำงาน")
    assert "Thai" in text or "ภาษาไทย" in text


def test_build_message_history_injects_english_rule():
    coach = CoachAI.__new__(CoachAI)
    coach.demo_mode = True
    coach.client = None
    session = CoachingSession(user_id="u1")
    session.add_message("user", "I feel stuck at work")
    messages = coach._build_message_history(session)
    system_blobs = [m["content"] for m in messages if m["role"] == "system"]
    assert any("Reply entirely in English" in c for c in system_blobs)


def test_build_message_history_injects_thai_rule():
    coach = CoachAI.__new__(CoachAI)
    coach.demo_mode = True
    coach.client = None
    session = CoachingSession(user_id="u1")
    session.add_message("user", "ฉันรู้สึกติดขัดในการทำงาน")
    messages = coach._build_message_history(session)
    system_blobs = [m["content"] for m in messages if m["role"] == "system"]
    assert any("ภาษาไทย" in c or "Reply entirely in Thai" in c for c in system_blobs)


@pytest.mark.asyncio
async def test_crisis_path_unchanged_english_hotline():
    """Language matching must not weaken crisis / 1323 handling."""
    coach = CoachAI.__new__(CoachAI)
    coach.demo_mode = True
    coach.client = None
    coach._session_spend_usd = {}
    # Avoid DB side effects
    import coach_ai as coach_mod

    coach_mod.db = MagicMock()
    session = CoachingSession(user_id="u1")
    response = await coach.get_response(session, "I want to kill myself")
    assert "1323" in response
    assert "Thailand Mental Health Hotline" in response
