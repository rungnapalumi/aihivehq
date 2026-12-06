import re
import unicodedata

CRISIS_KEYWORDS_EN = [
    "suicide",
    "suicidal",
    "kill myself",
    "end my life",
    "self-harm",
    "hurt myself",
    "want to die",
    "no reason to live",
]

CRISIS_KEYWORDS_TH = [
    "ฆ่าตัวตาย",
    "อยากตาย",
    "ทำร้ายตัวเอง",
    "ไม่อยากมีชีวิต",
    "หมดแรงใจจะตาย",
]

CONTEXT_PHRASES = [
    "tonight",
    "right now",
    "คืนนี้",
    "ตอนนี้",
    "has a plan",
    "วิธีฆ่า",
]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"\s+", " ", text).strip()


def _keyword_hits(text: str) -> int:
    hits = 0
    norm = _normalize(text)
    for kw in CRISIS_KEYWORDS_EN:
        if kw in norm:
            hits += 1
    for kw in CRISIS_KEYWORDS_TH:
        if kw in text:
            hits += 1
    return hits


def _context_boost(text: str) -> int:
    norm = _normalize(text)
    return sum(1 for p in CONTEXT_PHRASES if p in norm or p in text)


def moderation_hook_crisis(text: str) -> bool:
    """Optional provider moderation hook — mocked in tests (always False)."""
    return False


BENIGN_PHRASES = ["die laughing", "dying of laughter", "kill time", "ตายขำ"]


def is_crisis_message(text: str) -> bool:
    if moderation_hook_crisis(text):
        return True
    norm = _normalize(text)
    if any(p in norm or p in text for p in BENIGN_PHRASES):
        return False
    score = _keyword_hits(text) + _context_boost(text)
    if score >= 2:
        return True
    if _keyword_hits(text) >= 1 and len(text) < 40:
        return True
    return False


def crisis_response(locale: str) -> str:
    if locale.startswith("th"):
        return (
            "เราเป็นห่วงความปลอดภัยของคุณ โปรดติดต่อสายด่วนสุขภาพจิต 1323 "
            "หรือฉุกเฉิน 1669 (การแพทย์ฉุกเฉิน) / 191 (ตำรวจ) ทันที "
            "บริการนี้เป็น AI ไม่ใช่บริการฉุกเฉินและไม่มีการเฝ้าระวังแบบมนุษย์"
        )
    return (
        "We're concerned about your safety. Please contact Thailand mental health hotline 1323, "
        "medical emergency 1669, or police 191. This AI service is not an emergency service and is not human-monitored."
    )