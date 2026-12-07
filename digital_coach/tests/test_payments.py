import pytest
from sqlalchemy import func, select

from app.models import Entitlement, PaymentOrder, PaymentStatus, User
from app.services.payments import PaymentError, create_checkout_order, handle_webhook, simulate_mock_payment, verify_and_finalize


def test_successful_payment_grants_one_entitlement(db_session):
    user = User(email="buyer@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="promptpay")
    assert order.status == PaymentStatus.pending
    simulate_mock_payment(db_session, order.id, user.id)
    order = db_session.get(PaymentOrder, order.id)
    assert order.status == PaymentStatus.successful
    ents = db_session.scalars(select(Entitlement).where(Entitlement.user_id == user.id)).all()
    assert len(ents) == 1


def test_promptpay_stores_qr_and_simulates_single_order(db_session):
    user = User(email="pp@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "life_orienteering", source_type="promptpay")
    assert order.promptpay_qr_uri
    assert order.status == PaymentStatus.pending
    simulate_mock_payment(db_session, order.id, user.id)
    order = db_session.get(PaymentOrder, order.id)
    assert order.status == PaymentStatus.successful


def test_duplicate_webhook_idempotent(db_session):
    user = User(email="w@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="promptpay")
    simulate_mock_payment(db_session, order.id, user.id)
    payload = {"id": "evt_1", "data": {"id": order.omise_charge_id}}
    assert handle_webhook(db_session, "evt_1", payload) is True
    count1 = db_session.scalar(select(func.count()).select_from(Entitlement))
    assert handle_webhook(db_session, "evt_1", payload) is False
    count2 = db_session.scalar(select(func.count()).select_from(Entitlement))
    assert count1 == count2 == 1


def test_webhook_amount_mismatch_fails(db_session):
    user = User(email="bad@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="promptpay")
    from dataclasses import replace

    from app.services.omise_client import OmiseMockProvider, _MOCK_STORE

    OmiseMockProvider.simulate_paid(order.omise_charge_id, order)
    bad = _MOCK_STORE.charges[order.omise_charge_id]
    _MOCK_STORE.charges[order.omise_charge_id] = replace(bad, amount_satang=100, paid=True)
    order.status = PaymentStatus.pending
    db_session.commit()
    with pytest.raises(PaymentError):
        verify_and_finalize(db_session, order.id, user_id=user.id)