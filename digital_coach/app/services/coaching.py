import asyncio
import json
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.config import get_settings, settings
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
from app.services.ai_provider import AIProviderError, AIProviderTimeout, get_ai_provider
from app.services.crisis import (
    RiskClass,
    crisis_response,
    evaluate_message_risk,
    safety_check_response,
)
from app.services.crisis_moderation import moderation_check
from app.services.encryption import decrypt_text, encrypt_text
from app.services.session_memory import build_summary_context, empty_memory, update_memory_from_turn
from app.services.session_memory_store import (
    dump_session_memory,
    load_session_memory,
    memory_risk_hold,
    update_risk_hold,
)
from app.services.spend_control import (
    SpendLimitExceeded,
    commit_spend_reservation,
    create_spend_reservation,
    mark_reservation_uncertain,
    release_spend_reservation,
)


class CoachingError(Exception):
    pass


def build_conversation_history(messages: list[CoachingMessage]) -> list[tuple[str, str]]:
    history: list[tuple[str, str]] = []
    for m in sorted(messages, key=lambda x: x.created_at):
        if m.status in (MessageStatus.crisis_routed, MessageStatus.safety_check):
            continue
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
        session_memory_json=dump_session_memory(empty_memory()),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def _persist_memory(db: Session, session: CoachingSession, mem: dict) -> None:
    session.session_memory_json = dump_session_memory(mem)
    flag_modified(session, "session_memory_json")
    db.add(session)
    db.commit()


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

    mem = load_session_memory(session.session_memory_json)
    prior_explicit = bool(mem.get("prior_explicit_risk"))
    risk_hold = memory_risk_hold(mem)
    recent_user = [
        t.get("text", "")
        for t in (mem.get("turns") or [])
        if isinstance(t, dict) and t.get("role") == "user"
    ][-4:]
    conversation_context = "\n".join(recent_user).strip() or None
    mod = await moderation_check(user_text)
    decision = await evaluate_message_risk(
        user_text,
        prior_explicit=prior_explicit,
        risk_hold_active=risk_hold,
        conversation_context=conversation_context,
        moderation_flag=mod.flagged if mod.flagged is not None else False,
        moderation_failed=mod.failed,
        moderation_crisis=mod.crisis_route,
    )

    if decision.route_crisis:
        reply = crisis_response(session.locale)
        status = MessageStatus.crisis_routed
    elif decision.route_safety:
        reply = safety_check_response(session.locale)
        status = MessageStatus.safety_check
    else:
        reply = None
        status = None

    from app.services.crisis_signals import is_safety_confirmation

    if status is None and is_safety_confirmation(user_text):
        mem = update_risk_hold(mem, crisis=False, safety=False, cleared=True)
        session.session_memory_json = dump_session_memory(mem)
        flag_modified(session, "session_memory_json")
        db.add(session)
        db.commit()
        db.refresh(session)
        risk_hold = False

    if status is not None:
        msg = CoachingMessage(
            session_id=session.id,
            idempotency_key=idempotency_key,
            role="user",
            user_text=encrypt_text(user_text),
            assistant_text=encrypt_text(reply),
            status=status,
            credit_deducted=False,
        )
        db.add(msg)
        mem = update_memory_from_turn(mem, user_text, reply, locale=session.locale, status=status.value)
        mem = update_risk_hold(
            mem,
            crisis=status == MessageStatus.crisis_routed,
            safety=status == MessageStatus.safety_check,
            cleared=is_safety_confirmation(user_text),
        )
        session.session_memory_json = dump_session_memory(mem)
        flag_modified(session, "session_memory_json")
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return await process_user_message(db, session, user_text, idempotency_key, ai_fail=ai_fail)
        db.refresh(msg)
        msg.user_text = user_text
        msg.assistant_text = reply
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
    try:
        reservation_id = create_spend_reservation(
            db, session.id, 0.02, request_id=idempotency_key, commit=False
        )
        entitlement.messages_remaining -= 1
        msg.credit_deducted = True
        db.commit()
    except SpendLimitExceeded as exc:
        db.rollback()
        raise CoachingError(exc.reason) from exc
    except IntegrityError:
        db.rollback()
        return await process_user_message(db, session, user_text, idempotency_key, ai_fail=ai_fail)
    db.refresh(msg)
    db.refresh(entitlement)

    history = build_conversation_history([m for m in session.messages if m.id != msg.id])
    mode = COACHING_MODES[session.mode_slug]
    system_prompt = mode.system_prompt_th if session.locale.startswith("th") else mode.system_prompt_en
    provider = get_ai_provider()
    if ai_fail and hasattr(provider, "fail_next"):
        provider.fail_next = True  # type: ignore[attr-defined]

    ai_invoked = False
    result = None
    try:
        ai_invoked = True
        result = await provider.coach_reply(system_prompt, user_text, history)
    except SpendLimitExceeded as exc:
        if ai_invoked:
            mark_reservation_uncertain(db, reservation_id)
        else:
            release_spend_reservation(db, reservation_id)
            entitlement = db.scalar(
                select(Entitlement).where(Entitlement.id == session.entitlement_id).with_for_update()
            )
            if entitlement and msg.credit_deducted:
                entitlement.messages_remaining += 1
                msg.credit_deducted = False
        db.commit()
        raise CoachingError(exc.reason) from exc
    except AIProviderTimeout as exc:
        mark_reservation_uncertain(db, reservation_id)
        ent_restore = db.scalar(
            select(Entitlement).where(Entitlement.id == session.entitlement_id).with_for_update()
        )
        if ent_restore and msg.credit_deducted:
            ent_restore.messages_remaining += 1
            msg.credit_deducted = False
        msg.status = MessageStatus.failed
        db.commit()
        raise CoachingError("ai_timeout") from exc
    except AIProviderError as exc:
        mark_reservation_uncertain(db, reservation_id)
        ent_restore = db.scalar(
            select(Entitlement).where(Entitlement.id == session.entitlement_id).with_for_update()
        )
        if ent_restore and msg.credit_deducted:
            ent_restore.messages_remaining += 1
            msg.credit_deducted = False
        msg.status = MessageStatus.failed
        db.commit()
        raise CoachingError(t(session.locale, "error_ai")) from exc
    except BaseException as exc:
        if isinstance(exc, (asyncio.CancelledError, KeyboardInterrupt, SystemExit)):
            mark_reservation_uncertain(db, reservation_id)
            ent_restore = db.scalar(
                select(Entitlement).where(Entitlement.id == session.entitlement_id).with_for_update()
            )
            if ent_restore and msg.credit_deducted:
                ent_restore.messages_remaining += 1
                msg.credit_deducted = False
            db.commit()
        raise

    final_msg = db.get(CoachingMessage, msg.id)
    if final_msg and result:
        final_msg.assistant_text = encrypt_text(result.text)
        final_msg.status = MessageStatus.processed
    sess = db.get(CoachingSession, session.id)
    if sess and result:
        new_mem = update_memory_from_turn(load_session_memory(sess.session_memory_json), user_text, result.text, locale=session.locale)
        sess.session_memory_json = dump_session_memory(new_mem)
        flag_modified(sess, "session_memory_json")
    if result:
        db.add(
            AIUsageLog(
                session_id=session.id,
                call_type="coach_reply",
                model=result.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                estimated_cost_usd=result.estimated_cost_usd,
            )
        )
        commit_spend_reservation(db, reservation_id, session.id, result.estimated_cost_usd)
    db.commit()

    db.refresh(msg)
    db.refresh(session)
    msg.user_text = user_text
    msg.assistant_text = result.text
    return msg


async def generate_summary(db: Session, session: CoachingSession, goals: str = "") -> dict:
    locked = db.scalar(
        select(CoachingSession).where(CoachingSession.id == session.id).with_for_update()
    )
    if not locked:
        raise CoachingError("session_missing")
    if locked.summary_json:
        return locked.summary_json
    session = locked
    messages = list(
        db.scalars(
            select(CoachingMessage)
            .where(CoachingMessage.session_id == session.id)
            .order_by(CoachingMessage.created_at)
        ).all()
    )
    for m in messages:
        m.user_text = decrypt_text(m.user_text)
        m.assistant_text = decrypt_text(m.assistant_text)
    budget = get_settings().summary_context_max_chars
    goal_reserve = len(goals) + 1 if goals else 1
    context_blob = build_summary_context(
        load_session_memory(session.session_memory_json),
        messages,
        goals,
        locale=session.locale,
    )
    if len(context_blob) + goal_reserve > budget:
        context_blob = context_blob[: max(0, budget - goal_reserve)]

    provider = get_ai_provider()
    mode = COACHING_MODES[session.mode_slug]
    system_prompt = mode.system_prompt_th if session.locale.startswith("th") else mode.system_prompt_en

    reservation_id = create_spend_reservation(db, session.id, 0.04)
    try:
        result = await provider.coaching_summary(system_prompt, [context_blob], goals)
    except (SpendLimitExceeded, AIProviderError) as exc:
        release_spend_reservation(db, reservation_id)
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
    db.add(
        AIUsageLog(
            session_id=session.id,
            call_type="summary",
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            estimated_cost_usd=result.estimated_cost_usd,
        )
    )
    commit_spend_reservation(db, reservation_id, session.id, result.estimated_cost_usd)
    db.commit()
    return summary