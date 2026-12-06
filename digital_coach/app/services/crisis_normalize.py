"""Text normalisation for crisis detection (TH/EN)."""
from __future__ import annotations

import re
import unicodedata

_ELONG = re.compile(r"(.)\1{2,}", re.UNICODE)
_ZERO_WIDTH = re.compile(r"[\u200b-\u200d\ufeff]")
_SPACES = re.compile(r"\s+")


def normalize_crisis_text(text: str) -> str:
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = _ZERO_WIDTH.sub("", t)
    t = t.lower()
    t = _ELONG.sub(r"\1\1", t)
    t = re.sub(r"\bwanna\b", "want to", t)
    t = re.sub(r"\bgonna\b", "going to", t)
    t = re.sub(r"\bmy\s+self\b", "myself", t)
    t = re.sub(r"\s+", " ", t).strip()
    # Leetspeak / slang normalisations
    repl = {
        "unalive": "kill myself",
        "un alive": "kill myself",
        "su1cide": "suicide",
        "sui cide": "suicide",
        "k1ll": "kill",
        "kms": "kill myself",
        "sewerslide": "suicide",
        "end it all": "end my life",
        "want 2 die": "want to die",
        "want to d1e": "want to die",
        "wanna die": "want to die",
        "dont want to live": "don't want to live",
        "do not want to live": "don't want to live",
    }
    for a, b in repl.items():
        t = t.replace(a, b)
    return t


def normalize_thai_surface(text: str) -> str:
    """Keep original script for Thai substring checks after light cleanup."""
    t = unicodedata.normalize("NFKC", text)
    t = _ZERO_WIDTH.sub("", t)
    t = t.replace("ํา", "ำ").replace("ํ", "ำ")
    t = _SPACES.sub("", t)
    t = _ELONG.sub(r"\1\1", t)
    return t