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
from app.services.spend_control import SpendLimitExceeded, record_spend, reserve_spend


class CoachingError(Exception):
    pass


def get_session_for_user(db: Session, session_id: uuid.UUID, user_id: uuid.UUID) -> CoachingSession | None:
    return db.scalar(
        select(CoachingSession)
        .where(CoachingSession.id == session_id, CoachingSession.user_id == user_id)
        .options(selectinload(CoachingSession.messages))
    )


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
        return existing

    msg = CoachingMessage(
        session_id=session.id,
        idempotency_key=idempotency_key,
        role="user",
        user_text=user_text,
        status=MessageStatus.failed,
        credit_deducted=False,
    )
    db.add(msg)
    db.flush()

    if is_crisis_message(user_text):
        reply = crisis_response(session.locale)
        msg.assistant_text = reply
        msg.status = MessageStatus.crisis_routed
        db.commit()
        db.refresh(msg)
        return msg

    entitlement = db.get(Entitlement, session.entitlement_id, with_for_update=True)
    if not entitlement or entitlement.messages_remaining <= 0:
        raise CoachingError("no_messages_remaining")

    provider = get_ai_provider()
    if ai_fail and hasattr(provider, "fail_next"):
        provider.fail_next = True  # type: ignore[attr-defined]

    mode = COACHING_MODES[session.mode_slug]
    system_prompt = mode.system_prompt_th if session.locale.startswith("th") else mode.system_prompt_en
    history = [(m.role, m.assistant_text or m.user_text or "") for m in session.messages]

    try:
        reserve_spend(db, session, 0.02)
        result = await provider.coach_reply(system_prompt, user_text, history)
    except SpendLimitExceeded as exc:
        db.rollback()
        raise CoachingError(exc.reason) from exc
    except AIProviderError as exc:
        msg.status = MessageStatus.failed
        db.commit()
        raise CoachingError(t(session.locale, "error_ai")) from exc

    entitlement.messages_remaining -= 1
    msg.credit_deducted = True
    msg.assistant_text = result.text
    msg.status = MessageStatus.processed
    msg.role = "assistant"

    usage = AIUsageLog(
        session_id=session.id,
        call_type="coach_reply",
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        estimated_cost_usd=result.estimated_cost_usd,
    )
    db.add(usage)
    record_spend(db, session, result.estimated_cost_usd)
    db.commit()
    db.refresh(msg)
    return msg


async def generate_summary(db: Session, session: CoachingSession, goals: str = "") -> dict:
    provider = get_ai_provider()
    mode = COACHING_MODES[session.mode_slug]
    system_prompt = mode.system_prompt_th if session.locale.startswith("th") else mode.system_prompt_en
    lines = []
    for m in session.messages:
        if m.user_text:
            lines.append(f"user: {m.user_text[:200]}")
        if m.assistant_text:
            lines.append(f"assistant: {m.assistant_text[:200]}")

    try:
        reserve_spend(db, session, 0.04)
        result = await provider.coaching_summary(system_prompt, lines, goals)
    except (SpendLimitExceeded, AIProviderError) as exc:
        raise CoachingError("summary_failed") from exc

    try:
        summary = json.loads(result.text)
    except json.JSONDecodeError:
        summary = {
            "key_insights": [result.text[:500]],
            "user_goals": [goals] if goals else [],
            "action_plan": [],
            "next_steps": [],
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
    record_spend(db, session, result.estimated_cost_usd)
    db.commit()
    return summary