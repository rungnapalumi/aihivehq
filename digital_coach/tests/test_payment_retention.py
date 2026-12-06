from sqlalchemy import select

from app.models import PaymentOrder, User
from app.services.account import delete_user_account
from app.services.payments import create_checkout_order


def test_payment_records_survive_coaching_deletion(db_session):
    user = User(email="retain@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="card", token="tok")
    uid = user.id
    delete_user_account(db_session, uid)
    remaining = db_session.scalar(select(PaymentOrder).where(PaymentOrder.user_id == uid))
    assert remaining is not None
    user_left = db_session.get(User, uid)
    assert user_left and user_left.email.startswith("deleted-")
    assert remaining.external_order_id == order.external_order_id