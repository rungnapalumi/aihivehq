import asyncio

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models import CoachingSession, Entitlement, User
from app.services.coaching import build_conversation_history, process_user_message, start_session
from app.services.payments import create_checkout_order


def test_history_includes_user_and_assistant_roles(db_session):
    user = User(email="hist@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="card", token="tok")
    ent = db_session.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    session = start_session(db_session, user, ent)

    async def run():
        await process_user_message(db_session, session, "my goal", "k1")

    asyncio.run(run())
    loaded = db_session.scalar(
        select(CoachingSession).where(CoachingSession.id == session.id).options(selectinload(CoachingSession.messages))
    )
    history = build_conversation_history(list(loaded.messages))
    roles = [r for r, _ in history]
    assert "user" in roles
    assert "assistant" in roles