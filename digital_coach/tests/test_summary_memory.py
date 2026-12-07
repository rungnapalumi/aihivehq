import asyncio
import uuid

from app.models import CoachingMessage, CoachingSession, Entitlement, MessageStatus, User
from app.services.ai_provider import get_last_summary_context
from app.services.coaching import generate_summary, process_user_message, start_session
from app.services.encryption import encrypt_text
from app.services.session_memory import build_summary_context, empty_memory, update_memory_from_turn
from tests.conftest import paid_entitlement_for

START_MARKER = "UNIQUE_START_FACT_ALPHA_991"
MID_MARKER = "UNIQUE_MID_FACT_BETA_772"
END_MARKER = "UNIQUE_END_FACT_GAMMA_553"


def _synthetic_messages(session_id: uuid.UUID, count: int = 20) -> list[CoachingMessage]:
    msgs: list[CoachingMessage] = []
    for i in range(count):
        user_txt = f"turn {i} reflection"
        if i == 0:
            user_txt = START_MARKER
        elif i == count // 2:
            user_txt = MID_MARKER
        elif i == count - 1:
            user_txt = END_MARKER
        msgs.append(
            CoachingMessage(
                session_id=session_id,
                idempotency_key=f"k{i}",
                role="user",
                user_text=encrypt_text(user_txt),
                assistant_text=encrypt_text(f"coach reply {i}"),
                status=MessageStatus.processed,
                credit_deducted=True,
            )
        )
    return msgs


def test_build_summary_context_includes_start_mid_end(db_session):
    user = User(email="sum@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    ent = paid_entitlement_for(db_session, user)
    session = CoachingSession(
        user_id=user.id,
        entitlement_id=ent.id,
        mode_slug=ent.mode_slug,
        locale="en",
        session_memory_json=empty_memory(),
    )
    db_session.add(session)
    db_session.flush()
    mem = empty_memory()
    for m in _synthetic_messages(session.id, 20):
        ut = m.user_text
        at = m.assistant_text
        from app.services.encryption import decrypt_text

        mem = update_memory_from_turn(mem, decrypt_text(ut), decrypt_text(at))
    session.session_memory_json = mem
    db_session.add_all(_synthetic_messages(session.id, 20))
    db_session.flush()
    db_session.commit()
    from sqlalchemy import select

    msgs = list(db_session.scalars(select(CoachingMessage).where(CoachingMessage.session_id == session.id)))
    blob = build_summary_context(session.session_memory_json, msgs)
    assert START_MARKER in blob
    assert MID_MARKER in blob
    assert END_MARKER in blob


def test_summary_provider_receives_full_structured_blob(db_session):
    user = User(email="sum2@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    ent = paid_entitlement_for(db_session, user)
    session = start_session(db_session, user, ent)

    async def run():
        await process_user_message(db_session, session, START_MARKER, "s0")
        await process_user_message(db_session, session, "middle turn", "s1")
        await process_user_message(db_session, session, END_MARKER, "s2")
        await generate_summary(db_session, session, goals="career growth")

    asyncio.run(run())
    ctx = get_last_summary_context()
    assert START_MARKER in ctx
    assert END_MARKER in ctx