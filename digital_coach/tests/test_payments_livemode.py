import pytest
from dataclasses import replace

from app.models import PaymentStatus, User
from app.services.omise_client import OmiseMockProvider, _MOCK_STORE
from app.services.payment_provider import ChargeResult
from app.services.payments import PaymentError, create_checkout_order, verify_and_finalize


def test_invalid_mode_rejected(db_session):
    user = User(email="m@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    with pytest.raises(PaymentError, match="invalid_mode"):
        create_checkout_order(db_session, user, "not_a_mode", source_type="promptpay")


def test_card_source_rejected(db_session):
    user = User(email="c@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    with pytest.raises(PaymentError, match="promptpay_only"):
        create_checkout_order(db_session, user, "professional", source_type="card", token="tok")


def test_livemode_charge_rejected_in_test_env(db_session, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    from app.config import get_settings

    get_settings.cache_clear()
    user = User(email="live@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="promptpay")
    OmiseMockProvider.simulate_paid(order.omise_charge_id, order)
    prev = _MOCK_STORE.charges[order.omise_charge_id]
    _MOCK_STORE.charges[order.omise_charge_id] = replace(prev, is_test=False, paid=True)
    order.status = PaymentStatus.pending
    db_session.commit()
    with pytest.raises(PaymentError, match="livemode"):
        verify_and_finalize(db_session, order.id, user_id=user.id)
    get_settings.cache_clear()