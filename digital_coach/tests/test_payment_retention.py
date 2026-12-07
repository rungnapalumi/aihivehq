from sqlalchemy import select

from app.models import PaymentOrder, User
from app.services.account import delete_user_account
from tests.conftest import paid_entitlement_for


def test_payment_records_survive_coaching_deletion(db_session):
    user = User(email="retain@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    paid_entitlement_for(db_session, user)
    order = db_session.scalar(select(PaymentOrder).where(PaymentOrder.user_id == user.id))
    uid = user.id
    delete_user_account(db_session, uid)
    remaining = db_session.scalar(select(PaymentOrder).where(PaymentOrder.user_id == uid))
    assert remaining is not None
    user_left = db_session.get(User, uid)
    assert user_left and user_left.email.startswith("deleted-")
    assert remaining.external_order_id == order.external_order_id