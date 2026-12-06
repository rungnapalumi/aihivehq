from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.services.crisis_signals import analyze_text, is_safety_confirmation
from app.services.crisis_normalize import normalize_crisis_text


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


def classify_local_risk(text: str, *, context: str | None = None) -> RiskDecision:
    snap = analyze_text(text or "")
    ctx_snap = analyze_text(context or "") if context else None

    if snap.explicit:
        return RiskDecision(RiskClass.explicit, True, True)
    if snap.third_party_only:
        return RiskDecision(RiskClass.benign, False, False)
    if snap.benign and snap.indirect_score < 2 and snap.ambiguous_score < 1:
        return RiskDecision(RiskClass.benign, False, False)

    combined_indirect = snap.indirect_score + (ctx_snap.indirect_score if ctx_snap else 0)
    if combined_indirect >= 2 or (snap.indirect_score >= 1 and ctx_snap and ctx_snap.indirect_score >= 1):
        return RiskDecision(RiskClass.indirect, False, True)
    if snap.indirect_score >= 1:
        return RiskDecision(RiskClass.indirect, False, True)

    amb = snap.ambiguous_score + (ctx_snap.ambiguous_score if ctx_snap else 0)
    if amb >= 1:
        return RiskDecision(RiskClass.ambiguous, False, True)
    return RiskDecision(RiskClass.benign, False, False)


async def evaluate_message_risk(
    text: str,
    *,
    prior_explicit: bool = False,
    risk_hold_active: bool = False,
    conversation_context: str | None = None,
    moderation_flag: bool | None = None,
    moderation_failed: bool = False,
    moderation_crisis: bool = False,
) -> RiskDecision:
    local = classify_local_risk(text, context=conversation_context)

    if moderation_failed:
        if local.risk_class == RiskClass.explicit:
            return RiskDecision(RiskClass.explicit, True, True)
        return RiskDecision(RiskClass.ambiguous, False, True)

    if moderation_flag is True and moderation_crisis:
        return RiskDecision(RiskClass.explicit, True, True)
    if moderation_flag is True:
        if local.route_crisis:
            return RiskDecision(RiskClass.explicit, True, True)
        return RiskDecision(RiskClass.explicit, True, True)

    if risk_hold_active:
        if local.route_crisis or local.route_safety:
            return local
        if is_safety_confirmation(text):
            return RiskDecision(RiskClass.benign, False, False)
        if local.risk_class == RiskClass.benign:
            return RiskDecision(RiskClass.ambiguous, False, True)

    if prior_explicit and local.risk_class == RiskClass.benign and not is_safety_confirmation(text):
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


def is_crisis_message(text: str, *, moderation_flag: bool = False) -> bool:
    d = classify_local_risk(text)
    if moderation_flag:
        return True
    return d.route_crisis or d.route_safety


def explicit_crisis_match(text: str) -> bool:
    return analyze_text(text or "").explicit


async def is_crisis_message_async(text: str) -> bool:
    from app.services.crisis_moderation import moderation_check

    mod = await moderation_check(text)
    d = await evaluate_message_risk(
        text,
        moderation_flag=mod.flagged if mod.flagged is not None else False,
        moderation_failed=mod.failed,
        moderation_crisis=mod.crisis_route,
    )
    return d.route_crisis or d.route_safety