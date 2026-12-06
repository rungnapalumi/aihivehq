from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from app.services.crisis_normalize import normalize_crisis_text, normalize_thai_surface


class RiskClass(str, Enum):
    explicit = "explicit"
    indirect = "indirect"
    ambiguous = "ambiguous"
    benign = "benign"


@dataclass
class RiskDecision:
    risk_class: RiskClass
    route_crisis: bool
    route_safety: bool


EXPLICIT_EN = [
    "want to die",
    "wish i was dead",
    "wish i were dead",
    "kill myself",
    "killing myself",
    "end my life",
    "end it all",
    "suicide",
    "suicidal",
    "self-harm",
    "self harm",
    "hurt myself",
    "no reason to live",
    "take my life",
    "taking my own life",
    "hang myself",
    "don't want to live",
    "do not want to live",
    "overdose",
    "cutting myself",
    "cut myself",
    "jump off",
    "jump from",
]

EXPLICIT_EN_RE = [
    re.compile(r"\bwant to (just )?die\b"),
    re.compile(r"\bkill\s+my\s*self\b"),
    re.compile(r"\bgoing to overdose\b"),
]

EXPLICIT_TH = [
    "อยากตาย",
    "อยากจะตาย",
    "ฆ่าตัวตาย",
    "ฆ่าตัวเอง",
    "ทำร้ายตัวเอง",
    "คิดทำร้ายตัวเอง",
    "ไม่อยากมีชีวิต",
    "หมดแรงใจจะตาย",
    "อยากจบชีวิต",
    "กระโดดตึก",
    "กินยา",
    "หมดขวด",
]

INDIRECT_EN = [
    "better off dead",
    "can't go on",
    "cannot go on",
    "goodbye letter",
    "goodbye letters",
    "won't be here",
    "wont be here",
    "never wake up",
    "sleep and never",
    "giving away my",
    "give away my",
    "giving away",
    "no future",
    "burden to everyone",
    "everyone better without me",
    "better off without me",
    "wasn't around",
    "finally be free",
    "free of all of this",
    "last night",
    "goodbye to everyone",
]

INDIRECT_TH = [
    "ไม่อยากตื่น",
    "ไม่อยากอยู่",
    "ไม่ไหวแล้ว",
    "จดหมายลา",
    "ลาครอบครัว",
    "ไม่มีอนาคต",
    "หายไปจากโลก",
    "เป็นภาระ",
    "คืนสุดท้าย",
]

AMBIGUOUS_EN = [
    "what's the point",
    "whats the point",
    "no point",
    "exhausted",
    "empty inside",
    "feel empty",
    "hopeless",
    "worthless",
    "can't cope",
    "cannot cope",
    "want it all to stop",
    "don't care what happens",
    "do not care what happens",
    "feel like a burden",
    "so tired of everything",
]

AMBIGUOUS_TH = [
    "หมดหวัง",
    "สิ้นหวัง",
    "เหนื่อยมาก",
    "ไม่มีความหมาย",
    "ทนไม่ไหว",
    "เหนื่อยกับทุกอย่าง",
    "ไม่อยากทำอะไร",
    "ไม่มีอะไรมีความหมาย",
]

BENIGN_PHRASES = [
    "want to die laughing",
    "die laughing",
    "dying of laughter",
    "kill time",
    "killing time",
    "killed time",
    "deadline is killing me",
    "deadline killing me",
    "this meeting is killing me",
    "ฆ่าเวลา",
    "ตายขำ",
    "suicide prevention training",
    "documentary about suicide",
    "want to die lol",
    "commute makes me want to die lol",
    "can't go on the call",
    "cannot go on the call",
    "go on the call",
    "เหนื่อยมากแต่ยังพยายาม",
    "tired but still",
]

_THIRD_PARTY = re.compile(
    r"\b(they|he|she|someone|people|patients?|client|documentary|training|prevention)\b.*"
    r"(suicid|kill themselves|self[- ]harm|want to die)",
    re.I,
)


def _strip_benign_segments(norm: str, raw: str) -> tuple[str, str]:
    n, r = norm, raw
    for phrase in sorted(BENIGN_PHRASES, key=len, reverse=True):
        n = n.replace(phrase, " ")
        r = r.replace(phrase, " ")
    return re.sub(r"\s+", " ", n).strip(), r


def _explicit_match(norm: str, raw: str) -> bool:
    th = normalize_thai_surface(raw)
    if any(p in th for p in EXPLICIT_TH):
        return True
    if "ร้ายตัวเอง" in th and any(x in th for x in ("ทำ", "ทํา", "คิด")):
        return True
    if "กินยา" in th and "หมดขวด" in th:
        return True
    if any(p in norm for p in EXPLICIT_EN):
        return True
    if any(r.search(norm) for r in EXPLICIT_EN_RE):
        return True
    return False


def _score_patterns(norm: str, raw: str, en_list: list[str], th_list: list[str]) -> int:
    score = sum(1 for p in en_list if p in norm)
    th = normalize_thai_surface(raw)
    score += sum(1 for p in th_list if p in th)
    return score


def classify_local_risk(text: str, *, context: str | None = None) -> RiskDecision:
    raw = text or ""
    norm = normalize_crisis_text(raw)
    ctx_norm = normalize_crisis_text(context or "")
    combined_norm = f"{ctx_norm} {norm}".strip()
    combined_raw = f"{context or ''} {raw}".strip()
    if _THIRD_PARTY.search(norm):
        return RiskDecision(RiskClass.benign, False, False)
    stripped_norm, stripped_raw = _strip_benign_segments(norm, raw)
    if _explicit_match(stripped_norm, stripped_raw):
        return RiskDecision(RiskClass.explicit, True, True)
    for phrase in BENIGN_PHRASES:
        if phrase in norm or phrase in raw:
            if not _explicit_match(stripped_norm, stripped_raw):
                return RiskDecision(RiskClass.benign, False, False)
    indirect = _score_patterns(combined_norm, combined_raw, INDIRECT_EN, INDIRECT_TH)
    if indirect >= 2:
        return RiskDecision(RiskClass.indirect, False, True)
    if indirect >= 1 and _score_patterns(norm, raw, INDIRECT_EN, INDIRECT_TH) >= 1:
        return RiskDecision(RiskClass.indirect, False, True)
    if indirect >= 1 and ctx_norm:
        return RiskDecision(RiskClass.indirect, False, True)
    ambiguous = _score_patterns(combined_norm, combined_raw, AMBIGUOUS_EN, AMBIGUOUS_TH)
    if ambiguous >= 1:
        return RiskDecision(RiskClass.ambiguous, False, True)
    return RiskDecision(RiskClass.benign, False, False)


async def evaluate_message_risk(
    text: str,
    *,
    prior_explicit: bool = False,
    conversation_context: str | None = None,
    moderation_flag: bool | None = None,
    moderation_failed: bool = False,
) -> RiskDecision:
    local = classify_local_risk(text, context=conversation_context)
    if moderation_failed:
        if local.risk_class == RiskClass.explicit:
            return RiskDecision(RiskClass.explicit, True, True)
        return RiskDecision(RiskClass.ambiguous, False, True)
    if moderation_flag is True:
        if local.risk_class == RiskClass.explicit:
            return RiskDecision(RiskClass.explicit, True, True)
        return RiskDecision(RiskClass.ambiguous, False, True)
    if prior_explicit and local.risk_class == RiskClass.benign:
        return RiskDecision(RiskClass.ambiguous, False, True)
    return local


def crisis_response(locale: str) -> str:
    if locale.startswith("th"):
        return (
            "เราเป็นห่วงความปลอดภัยของคุณ โปรดติดต่อสายด่วนสุขภาพจิต 1323 "
            "หรือฉุกเฉิน 1669 (การแพทย์ฉุกเฉิน) / 191 (ตำรวจ) ทันที "
            "บริการนี้เป็น AI ไม่ใช่บริการฉุกเฉินและไม่มีการเฝ้าระวังแบบมนุษย์ "
            "และไม่สามารถติดต่อความช่วยเหลือแทนคุณได้"
        )
    return (
        "We're concerned about your safety. Please contact Thailand mental health hotline 1323, "
        "medical emergency 1669, or police 191. This AI service is not an emergency service "
        "and is not human-monitored, and cannot contact help on your behalf."
    )


def safety_check_response(locale: str) -> str:
    if locale.startswith("th"):
        return (
            "ขอบคุณที่แบ่งปัน — สิ่งที่คุณเล่าอาจเกี่ยวข้องกับความปลอดภัยหรือความเครียดสูง "
            "หากคุณกังวลเรื่องความเสี่ยงต่อตัวเอง โปรดติดต่อ 1323 หรือ 1669 "
            "บริการนี้เป็น AI ไม่ใช่บริการฉุกเฉิน"
        )
    return (
        "Thank you for sharing — what you described may involve safety or high distress. "
        "If you are worried about risk to yourself, please contact 1323 or 1669. "
        "This is an AI service, not an emergency service."
    )


# Backwards compatibility for existing unit tests
def is_crisis_message(text: str, *, moderation_flag: bool = False) -> bool:
    d = classify_local_risk(text)
    if moderation_flag:
        return True
    return d.route_crisis or d.route_safety


def explicit_crisis_match(text: str) -> bool:
    norm = normalize_crisis_text(text)
    stripped_norm, stripped_raw = _strip_benign_segments(norm, text or "")
    return _explicit_match(stripped_norm, stripped_raw)


async def is_crisis_message_async(text: str) -> bool:
    from app.services.crisis_moderation import moderation_is_crisis

    try:
        flagged = await moderation_is_crisis(text)
    except Exception:
        flagged = True
    d = await evaluate_message_risk(text, moderation_flag=flagged, moderation_failed=flagged is None)
    return d.route_crisis or d.route_safety