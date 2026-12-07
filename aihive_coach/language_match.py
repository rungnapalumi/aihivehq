"""
Detect user-message language for Coach reply matching.

Crisis / hotline handling must NOT go through these helpers — callers keep
the crisis short-circuit unchanged.
"""
from __future__ import annotations

import re

_THAI_RE = re.compile(r"[\u0e00-\u0e7f]")


def contains_thai(text: str) -> bool:
    return bool(_THAI_RE.search(text or ""))


def reply_language_instruction(user_message: str) -> str:
    """
    Instruction appended for the model: mirror the latest user message language.
    """
    if contains_thai(user_message):
        return (
            "Language rule: The user's latest message is in Thai. "
            "Reply entirely in Thai (ภาษาไทย). Do not switch to English "
            "unless the user writes in English."
        )
    return (
        "Language rule: The user's latest message is in English (or non-Thai). "
        "Reply entirely in English. Do not reply in Thai unless the user "
        "writes in Thai."
    )
