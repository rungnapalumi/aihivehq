from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.database import engine
from app.models import Entitlement, User
from app.services.payments import create_checkout_order, simulate_mock_payment
from tests.conftest import paid_entitlement_for


def test_data_persists_across_connections(db_session):
    user = User(email="persist@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "career_leadership", source_type="promptpay")

    simulate_mock_payment(db_session, order.id, user.id)
    order_id = order.id
    db_session.commit()

    fresh = sessionmaker(bind=engine)()
    loaded = fresh.get(type(order), order_id)
    assert loaded is not None
    ent = fresh.scalar(select(Entitlement).where(Entitlement.payment_order_id == order_id))
    assert ent.messages_remaining == 20
    fresh.close()