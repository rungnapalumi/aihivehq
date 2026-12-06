import asyncio

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import Entitlement, SpendBudget, User
from app.services.coaching import CoachingError, process_user_message, start_session
from app.services.payments import PaymentError, create_checkout_order
from app.services.spend_control import can_accept_new_purchase


def test_cumulative_cap_blocks_new_purchases(db_session):
    budget = db_session.get(SpendBudget, 1)
    budget.cumulative_spend_usd = settings.ai_cumulative_cap_usd
    db_session.commit()
    assert can_accept_new_purchase(db_session) is False


def test_new_purchase_blocked_when_cap_hit(db_session):
    user = User(email="cap@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    budget = db_session.get(SpendBudget, 1)
    budget.cumulative_spend_usd = settings.ai_cumulative_cap_usd
    db_session.commit()
    with pytest.raises(PaymentError):
        create_checkout_order(db_session, user, "professional", source_type="card", token="tok")


def test_session_spend_limit_enforced(db_session):
    user = User(email="spend@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="card", token="tok")
    ent = db_session.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    session = start_session(db_session, user, ent)
    session.session_spend_usd = settings.ai_session_spend_limit_usd
    db_session.commit()

    async def run():
        with pytest.raises(CoachingError):
            await process_user_message(db_session, session, "hello", "spend-key")

    asyncio.run(run())