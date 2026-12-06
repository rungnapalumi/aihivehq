import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.i18n import t
from app.modes import COACHING_MODES
from app.models import (
    AIUsageLog,
    CoachingMessage,
    CoachingSession,
    Entitlement,
    MessageStatus,
    User,
)
from app.services.ai_provider import AIProviderError, get_ai_provider
from app.services.crisis import crisis_response, is_crisis_message
from app.services.encryption import decrypt_text, encrypt_text
from app.services.spend_control import SpendLimitExceeded, commit_spend, reserve_spend_budget


class CoachingError(Exception):
    pass


def build_conversation_history(messages: list[CoachingMessage]) -> list[tuple[str, str]]:
    history: list[tuple[str, str]] = []
    for m in sorted(messages, key=lambda x: x.created_at):
        if m.user_text:
            history.append(("user", decrypt_text(m.user_text) or ""))
        if m.assistant_text:
            history.append(("assistant", decrypt_text(m.assistant_text) or ""))
    return history


def get_session_for_user(db: Session, session_id: uuid.UUID, user_id: uuid.UUID) -> CoachingSession | None:
    session = db.scalar(
        select(CoachingSession)
        .where(CoachingSession.id == session_id, CoachingSession.user_id == user_id)
        .options(selectinload(CoachingSession.messages))
    )
    if session:
        for m in session.messages:
            m.user_text = decrypt_text(m.user_text)
            m.assistant_text = decrypt_text(m.assistant_text)
    return session


def start_session(db: Session, user: User, entitlement: Entitlement) -> CoachingSession:
    session = CoachingSession(
        user_id=user.id,
        entitlement_id=entitlement.id,
        mode_slug=entitlement.mode_slug,
        locale=user.locale,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


async def process_user_message(
    db: Session,
    session: CoachingSession,
    user_text: str,
    idempotency_key: str,
    *,
    ai_fail: bool = False,
) -> CoachingMessage:
    existing = db.scalar(
        select(CoachingMessage).where(
            CoachingMessage.session_id == session.id,
            CoachingMessage.idempotency_key == idempotency_key,
        )
    )
    if existing:
        existing.user_text = decrypt_text(existing.user_text)
        existing.assistant_text = decrypt_text(existing.assistant_text)
        return existing

    if is_crisis_message(user_text):
        msg = CoachingMessage(
            session_id=session.id,
            idempotency_key=idempotency_key,
            role="user",
            user_text=encrypt_text(user_text),
            assistant_text=encrypt_text(crisis_response(session.locale)),
            status=MessageStatus.crisis_routed,
            credit_deducted=False,
        )
        db.add(msg)
        db.commit()
        db.refresh(msg)
        msg.user_text = user_text
        msg.assistant_text = crisis_response(session.locale)
        return msg

    entitlement = db.scalar(
        select(Entitlement).where(Entitlement.id == session.entitlement_id).with_for_update()
    )
    if not entitlement or entitlement.messages_remaining <= 0:
        db.rollback()
        raise CoachingError("no_messages_remaining")

    msg = CoachingMessage(
        session_id=session.id,
        idempotency_key=idempotency_key,
        role="user",
        user_text=encrypt_text(user_text),
        status=MessageStatus.failed,
        credit_deducted=False,
    )
    db.add(msg)
    db.commit()

    history = build_conversation_history(
        [m for m in session.messages if m.id != msg.id]
    )
    mode = COACHING_MODES[session.mode_slug]
    system_prompt = mode.system_prompt_th if session.locale.startswith("th") else mode.system_prompt_en
    provider = get_ai_provider()
    if ai_fail and hasattr(provider, "fail_next"):
        provider.fail_next = True  # type: ignore[attr-defined]

    try:
        reservation = reserve_spend_budget(db, session.id, 0.02)
        result = await provider.coach_reply(system_prompt, user_text, history)
    except SpendLimitExceeded as exc:
        raise CoachingError(exc.reason) from exc
    except AIProviderError as exc:
        msg.status = MessageStatus.failed
        db.commit()
        raise CoachingError(t(session.locale, "error_ai")) from exc

    entitlement = db.scalar(
        select(Entitlement).where(Entitlement.id == session.entitlement_id).with_for_update()
    )
    if not entitlement or entitlement.messages_remaining <= 0:
        db.rollback()
        raise CoachingError("no_messages_remaining")

    entitlement.messages_remaining -= 1
    msg.credit_deducted = True
    msg.assistant_text = encrypt_text(result.text)
    msg.status = MessageStatus.processed

    usage = AIUsageLog(
        session_id=session.id,
        call_type="coach_reply",
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        estimated_cost_usd=result.estimated_cost_usd,
    )
    db.add(usage)
    commit_spend(db, session.id, reservation, result.estimated_cost_usd)
    db.commit()
    db.refresh(msg)
    msg.user_text = user_text
    msg.assistant_text = result.text
    return msg


async def generate_summary(db: Session, session: CoachingSession, goals: str = "") -> dict:
    lines = []
    for m in sorted(session.messages, key=lambda x: x.created_at):
        ut = decrypt_text(m.user_text)
        at = decrypt_text(m.assistant_text)
        if ut:
            lines.append(f"user: {ut[:200]}")
        if at:
            lines.append(f"assistant: {at[:200]}")

    provider = get_ai_provider()
    mode = COACHING_MODES[session.mode_slug]
    system_prompt = mode.system_prompt_th if session.locale.startswith("th") else mode.system_prompt_en

    try:
        reservation = reserve_spend_budget(db, session.id, 0.04)
        result = await provider.coaching_summary(system_prompt, lines, goals)
    except (SpendLimitExceeded, AIProviderError) as exc:
        raise CoachingError("summary_failed") from exc

    try:
        summary = json.loads(result.text)
    except json.JSONDecodeError:
        summary = {
            "key_insights": [],
            "user_goals": [goals] if goals else [],
            "action_plan": [],
            "next_steps": [],
            "raw_excerpt": result.text[:500],
        }

    session.summary_json = summary
    usage = AIUsageLog(
        session_id=session.id,
        call_type="summary",
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        estimated_cost_usd=result.estimated_cost_usd,
    )
    db.add(usage)
    commit_spend(db, session.id, reservation, result.estimated_cost_usd)
    db.commit()
    return summary