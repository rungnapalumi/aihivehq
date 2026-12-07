import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.modes import mode_slugs
from app.models import Entitlement, PaymentOrder, PaymentStatus, PaymentWebhookEvent
from app.services.omise_client import OmiseCredentialError, OmiseMockProvider, get_payment_provider
from app.services.payment_policy import (
    PaymentPolicyError,
    charge_livemode_matches_env,
    should_grant_entitlement,
    validate_charge_integrity,
)
from app.services.payment_provider import ChargeRequest, ChargeResult
from app.services.spend_control import can_accept_new_purchase


class PaymentError(Exception):
    pass


def _external_order_id() -> str:
    return f"aihive_{secrets.token_hex(12)}"


def _validate_mode(mode_slug: str) -> None:
    if mode_slug not in mode_slugs():
        raise PaymentError("invalid_mode")


def _apply_charge_to_order(db: Session, order: PaymentOrder, charge: ChargeResult) -> PaymentOrder:
    order.is_test = charge.is_test
    if should_grant_entitlement(charge, external_order_id=order.external_order_id):
        try:
            validate_charge_integrity(charge, external_order_id=order.external_order_id)
        except PaymentPolicyError as exc:
            order.status = PaymentStatus.failed
            db.commit()
            raise PaymentError(str(exc)) from exc
        order.status = PaymentStatus.successful
        _grant_entitlement(db, order)
    elif charge.status in ("failed", "expired", "cancelled"):
        order.status = PaymentStatus(charge.status)
    elif not charge.paid:
        order.status = PaymentStatus.pending
    elif charge.paid and not charge_livemode_matches_env(charge):
        order.status = PaymentStatus.failed
        db.commit()
        raise PaymentError("livemode_mismatch")
    else:
        order.status = PaymentStatus.failed
    db.commit()
    db.refresh(order)
    return order


def create_checkout_order(
    db: Session,
    user,
    mode_slug: str,
    source_type: str = "promptpay",
    token: str | None = None,
    utm_channel: str | None = None,
    utm_payload: dict | None = None,
) -> PaymentOrder:
    _validate_mode(mode_slug)
    if settings.is_secure_env() and settings.payment_provider == "omise_mock":
        raise PaymentError("mock_payments_forbidden")
    if source_type != "promptpay":
        raise PaymentError("promptpay_only")
    if not can_accept_new_purchase(db):
        raise PaymentError("capacity_insufficient")

    amount_satang = settings.product_price_satang
    order = PaymentOrder(
        user_id=user.id,
        external_order_id=_external_order_id(),
        amount_satang=amount_satang,
        currency="THB",
        mode_slug=mode_slug,
        source_type="promptpay",
        status=PaymentStatus.pending,
        is_test=True,
        utm_channel=utm_channel,
        utm_payload=utm_payload,
    )
    db.add(order)
    db.flush()

    provider = get_payment_provider()
    try:
        charge = provider.create_charge(
            ChargeRequest(
                amount_satang=amount_satang,
                currency="THB",
                order_id=order.external_order_id,
                source_type="promptpay",
                token=None,
                return_uri=f"{settings.public_base_url}/payments/return/{order.id}",
            )
        )
    except OmiseCredentialError as exc:
        db.rollback()
        raise PaymentError(str(exc)) from exc
    order.omise_charge_id = charge.charge_id
    order.promptpay_qr_uri = charge.qr_image_uri or charge.authorize_uri
    if charge.paid:
        return _apply_charge_to_order(db, order, charge)
    db.commit()
    db.refresh(order)
    return order


def _grant_entitlement(db: Session, order: PaymentOrder) -> Entitlement | None:
    existing = db.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    if existing:
        return existing
    ent = Entitlement(
        user_id=order.user_id,
        payment_order_id=order.id,
        messages_total=settings.product_messages,
        messages_remaining=settings.product_messages,
        mode_slug=order.mode_slug,
    )
    db.add(ent)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return db.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    return ent


def verify_and_finalize(db: Session, order_id: uuid.UUID, user_id: uuid.UUID | None = None) -> PaymentOrder:
    order = db.get(PaymentOrder, order_id)
    if not order or not order.omise_charge_id:
        raise PaymentError("order_not_found")
    if user_id and order.user_id != user_id:
        raise PaymentError("forbidden")
    if order.status == PaymentStatus.successful:
        return order
    provider = get_payment_provider()
    charge = provider.retrieve_charge(order.omise_charge_id)
    return _apply_charge_to_order(db, order, charge)


def handle_webhook(db: Session, event_id: str, payload: dict) -> bool:
    try:
        if db.scalar(select(PaymentWebhookEvent).where(PaymentWebhookEvent.event_id == event_id)):
            return False
        db.add(PaymentWebhookEvent(provider="omise", event_id=event_id, payload=payload))
        db.flush()
    except IntegrityError:
        db.rollback()
        return False
    charge_id = None
    data = payload.get("data") or payload
    if isinstance(data, dict):
        charge_id = data.get("id")
    if charge_id:
        order = db.scalar(select(PaymentOrder).where(PaymentOrder.omise_charge_id == charge_id))
        if order:
            try:
                verify_and_finalize(db, order.id)
            except (PaymentError, IntegrityError):
                db.rollback()
                return False
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True


def simulate_mock_payment(db: Session, order_id: uuid.UUID, user_id: uuid.UUID) -> PaymentOrder:
    if not settings.is_dev_env() or not settings.allow_dev_payment_simulation:
        raise PaymentError("simulation_disabled")
    order = db.get(PaymentOrder, order_id)
    if not order:
        raise PaymentError("order_not_found")
    if order.user_id != user_id:
        raise PaymentError("forbidden")
    if order.omise_charge_id and isinstance(get_payment_provider(), OmiseMockProvider):
        OmiseMockProvider.simulate_paid(order.omise_charge_id, order)
    return verify_and_finalize(db, order.id, user_id=user_id)