"""
Pure helpers for Tutor lesson UI flow (no Streamlit / no API).

Fixes:
- Custom topic vs preset selection
- Single assistant bubble per user turn (feedback + next chunk combined)
"""
from __future__ import annotations

from typing import Optional, Tuple


def resolve_lesson_topic(typed_topic: Optional[str], preset_topic: Optional[str] = None) -> str:
    """
    Prefer the user's typed custom topic when non-empty; otherwise use preset.

    Typing 'Fractions' must win over a leftover preset like 'Algebra'.
    """
    typed = (typed_topic or "").strip()
    if typed:
        return typed
    return (preset_topic or "").strip()


def topic_is_valid(topic: str, min_len: int = 3) -> bool:
    return len((topic or "").strip()) >= min_len


def is_lesson_wrap_up(next_chunk: str) -> bool:
    text = (next_chunk or "").lower()
    return "completed this lesson" in text or "wrap" in text


def combine_tutor_assistant_turn(
    feedback: str,
    next_chunk: str,
) -> Tuple[Optional[str], bool]:
    """
    Build at most one assistant message for a user answer turn.

    Returns (message_content, is_question).
    If next_chunk signals wrap-up, returns feedback-only with is_question=False
    (caller should then generate the summary).
    """
    feedback = (feedback or "").strip()
    next_chunk = (next_chunk or "").strip()

    if is_lesson_wrap_up(next_chunk):
        return (feedback or None, False)

    parts = [p for p in (feedback, next_chunk) if p]
    if not parts:
        return (None, False)
    return ("\n\n".join(parts), True)
