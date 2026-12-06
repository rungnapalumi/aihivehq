import uuid

import pytest
from sqlalchemy import func, select

from app.models import Entitlement, PaymentOrder, PaymentStatus, User
from app.services.payments import create_checkout_order, handle_webhook, verify_and_finalize
from app.services.omise_client import OmiseMockProvider


def test_successful_payment_grants_one_entitlement(db_session):
    user = User(email="buyer@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="card", token="tok_test")
    assert order.status == PaymentStatus.successful
    ents = db_session.scalars(select(Entitlement).where(Entitlement.user_id == user.id)).all()
    assert len(ents) == 1
    assert ents[0].messages_remaining == 20


def test_duplicate_webhook_idempotent(db_session):
    user = User(email="w@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="card", token="tok_test")
    payload = {"id": "evt_1", "data": {"id": order.omise_charge_id}}
    assert handle_webhook(db_session, "evt_1", payload) is True
    count1 = db_session.scalar(select(func.count()).select_from(Entitlement))
    assert handle_webhook(db_session, "evt_1", payload) is False
    count2 = db_session.scalar(select(func.count()).select_from(Entitlement))
    assert count1 == count2 == 1


def test_promptpay_pending_then_verify(db_session):
    user = User(email="pp@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    order = create_checkout_order(db_session, user, "life_orienteering", source_type="promptpay")
    assert order.status == PaymentStatus.pending
    OmiseMockProvider.mark_paid(order.omise_charge_id)
    verify_and_finalize(db_session, order.id)
    order = db_session.get(PaymentOrder, order.id)
    assert order.status == PaymentStatus.successful