import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.modes import mode_slugs
from app.models import Entitlement, PaymentOrder, PaymentStatus, PaymentWebhookEvent
from app.services.omise_client import OmiseMockProvider, get_payment_provider
from app.services.payment_provider import ChargeRequest, ChargeResult
from app.services.spend_control import can_accept_new_purchase


class PaymentError(Exception):
    pass


def _external_order_id() -> str:
    return f"aihive_{secrets.token_hex(12)}"


def _validate_mode(mode_slug: str) -> None:
    if mode_slug not in mode_slugs():
        raise PaymentError("invalid_mode")


def _validate_charge_for_order(charge: ChargeResult, order: PaymentOrder) -> None:
    if charge.amount_satang != settings.product_price_satang:
        raise PaymentError("amount_mismatch")
    if (charge.currency or "THB").upper() != "THB":
        raise PaymentError("currency_mismatch")
    if charge.metadata_order_id and charge.metadata_order_id != order.external_order_id:
        raise PaymentError("order_reference_mismatch")
    if settings.is_secure_env() and charge.is_test is False:
        raise PaymentError("livemode_not_allowed_in_secure_env")
    if settings.is_dev_env() and charge.is_test is False and settings.payment_provider == "omise_mock":
        raise PaymentError("livemode_in_mock_env")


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
    order.omise_charge_id = charge.charge_id
    order.promptpay_qr_uri = charge.qr_image_uri or charge.authorize_uri
    order.is_test = charge.is_test
    if charge.paid:
        _validate_charge_for_order(charge, order)
        order.status = PaymentStatus.successful
        order.is_test = charge.is_test
        _grant_entitlement(db, order)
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
    order.is_test = charge.is_test
    if charge.paid:
        try:
            _validate_charge_for_order(charge, order)
        except PaymentError:
            order.status = PaymentStatus.failed
            db.commit()
            raise
        order.status = PaymentStatus.successful
        _grant_entitlement(db, order)
    elif charge.status in ("failed", "expired", "cancelled"):
        order.status = PaymentStatus(charge.status)
    db.commit()
    db.refresh(order)
    return order


def handle_webhook(db: Session, event_id: str, payload: dict) -> bool:
    if db.scalar(select(PaymentWebhookEvent).where(PaymentWebhookEvent.event_id == event_id)):
        return False
    db.add(PaymentWebhookEvent(provider="omise", event_id=event_id, payload=payload))
    charge_id = None
    data = payload.get("data") or payload
    if isinstance(data, dict):
        charge_id = data.get("id")
    if charge_id:
        order = db.scalar(select(PaymentOrder).where(PaymentOrder.omise_charge_id == charge_id))
        if order:
            verify_and_finalize(db, order.id)
    db.commit()
    return True


def simulate_mock_payment(db: Session, order_id: uuid.UUID, user_id: uuid.UUID) -> PaymentOrder:
    if not settings.is_dev_env() or not settings.allow_dev_payment_simulation:
        raise PaymentError("simulation_disabled")
    order = db.get(PaymentOrder, order_id)
    if not order or order.user_id != user_id:
        raise PaymentError("order_not_found")
    if order.omise_charge_id and isinstance(get_payment_provider(), OmiseMockProvider):
        OmiseMockProvider.simulate_paid(order.omise_charge_id, order)
    return verify_and_finalize(db, order.id, user_id=user_id)