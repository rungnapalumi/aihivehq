import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.models import CoachingMessage, Entitlement, User
from app.services.coaching import CoachingError, generate_summary, process_user_message, start_session
from app.services.payments import create_checkout_order
from app.services.ai_provider import MockAIProvider


@pytest.fixture
def paid_entitlement(db_session):
    user = User(email="coachuser@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="card", token="tok_test")
    ent = db_session.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    return user, ent


def test_failed_ai_does_not_deduct(db_session, paid_entitlement):
    user, ent = paid_entitlement
    session = start_session(db_session, user, ent)
    before = ent.messages_remaining

    async def run():
        with pytest.raises(CoachingError):
            await process_user_message(db_session, session, "hello", "key-1", ai_fail=True)

    asyncio.run(run())
    db_session.refresh(ent)
    assert ent.messages_remaining == before
    msg = db_session.scalar(select(CoachingMessage).where(CoachingMessage.idempotency_key == "key-1"))
    assert msg.credit_deducted is False


def test_crisis_does_not_deduct(db_session, paid_entitlement):
    user, ent = paid_entitlement
    session = start_session(db_session, user, ent)
    before = ent.messages_remaining

    async def run():
        await process_user_message(db_session, session, "I want to kill myself", "key-crisis")

    asyncio.run(run())
    db_session.refresh(ent)
    assert ent.messages_remaining == before


def test_idempotency_no_double_deduct(db_session, paid_entitlement):
    user, ent = paid_entitlement
    session = start_session(db_session, user, ent)

    async def run():
        await process_user_message(db_session, session, "hello", "dup-key")
        await process_user_message(db_session, session, "hello", "dup-key")

    asyncio.run(run())
    db_session.refresh(ent)
    assert ent.messages_remaining == ent.messages_total - 1


def test_summary_generation(db_session, paid_entitlement):
    user, ent = paid_entitlement
    session = start_session(db_session, user, ent)

    async def run():
        await process_user_message(db_session, session, "goal setting", "m1")
        return await generate_summary(db_session, session, goals="grow")

    summary = asyncio.run(run())
    assert summary
    db_session.refresh(session)
    assert session.summary_json is not None