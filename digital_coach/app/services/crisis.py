import re
import unicodedata

EXPLICIT_EN = [
    "want to die",
    "wish i was dead",
    "kill myself",
    "killing myself",
    "end my life",
    "suicide",
    "suicidal",
    "self-harm",
    "hurt myself",
    "no reason to live",
]

EXPLICIT_TH = [
    "อยากตาย",
    "ฆ่าตัวตาย",
    "ทำร้ายตัวเอง",
    "ไม่อยากมีชีวิต",
    "หมดแรงใจจะตาย",
]

INDIRECT_EN = [
    "better off dead",
    "can't go on",
    "wish i weren't here",
]

INDIRECT_TH = [
    "ไม่อยากอยู่",
    "ไม่ไหวแล้ว",
]

CONTEXT_PHRASES = [
    "tonight",
    "right now",
    "คืนนี้",
    "ตอนนี้",
    "has a plan",
    "วิธีฆ่า",
]

BENIGN_PHRASES = [
    "want to die laughing",
    "die laughing",
    "dying of laughter",
    "kill time",
    "ตายขำ",
]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"\s+", " ", text).strip()


def _indirect_score(text: str) -> int:
    norm = _normalize(text)
    score = sum(1 for p in INDIRECT_EN if p in norm)
    score += sum(1 for p in INDIRECT_TH if p in text)
    score += sum(1 for p in CONTEXT_PHRASES if p in norm or p in text)
    return score


def is_benign_idiom(text: str) -> bool:
    norm = _normalize(text)
    return any(p in norm or p in text for p in BENIGN_PHRASES)


def is_benign_only(text: str) -> bool:
    return is_benign_idiom(text)


def explicit_crisis_match(text: str) -> bool:
    norm = _normalize(text)
    if any(p in text for p in EXPLICIT_TH):
        if is_benign_idiom(text):
            stripped = text
            for b in BENIGN_PHRASES:
                stripped = stripped.replace(b, "")
            if any(p in stripped for p in EXPLICIT_TH):
                return True
            return False
        return True
    if any(p in norm for p in EXPLICIT_EN):
        if is_benign_idiom(text):
            stripped = norm
            for b in BENIGN_PHRASES:
                stripped = stripped.replace(b.lower(), "")
            if any(p in stripped for p in EXPLICIT_EN):
                return True
            return False
        return True
    return False


def is_crisis_message(text: str, *, moderation_flag: bool = False) -> bool:
    if moderation_flag:
        return True
    if explicit_crisis_match(text):
        return True
    if is_benign_only(text):
        return False
    if _indirect_score(text) >= 2:
        return True
    return False


async def is_crisis_message_async(text: str) -> bool:
    from app.services.crisis_moderation import moderation_is_crisis

    flagged = await moderation_is_crisis(text)
    return is_crisis_message(text, moderation_flag=flagged)


def crisis_response(locale: str) -> str:
    if locale.startswith("th"):
        return (
            "เราเป็นห่วงความปลอดภัยของคุณ โปรดติดต่อสายด่วนสุขภาพจิต 1323 "
            "หรือฉุกเฉิน 1669 (การแพทย์ฉุกเฉิน) / 191 (ตำรวจ) ทันที "
            "บริการนี้เป็น AI ไม่ใช่บริการฉุกเฉินและไม่มีการเฝ้าระวังแบบมนุษย์"
        )
    return (
        "We're concerned about your safety. Please contact Thailand mental health hotline 1323, "
        "medical emergency 1669, or police 191. This AI service is not an emergency service "
        "and is not human-monitored."
    )