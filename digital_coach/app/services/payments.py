import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Entitlement, PaymentOrder, PaymentStatus, PaymentWebhookEvent, User
from app.services.omise_client import OmiseMockProvider, get_payment_provider
from app.services.payment_provider import ChargeRequest
from app.services.spend_control import can_accept_new_purchase


class PaymentError(Exception):
    pass


def _external_order_id() -> str:
    return f"aihive_{secrets.token_hex(12)}"


def create_checkout_order(
    db: Session,
    user: User,
    mode_slug: str,
    source_type: str = "promptpay",
    token: str | None = None,
    utm_channel: str | None = None,
    utm_payload: dict | None = None,
) -> PaymentOrder:
    if not can_accept_new_purchase(db):
        raise PaymentError("capacity_insufficient")

    amount_satang = settings.product_price_thb * 100
    order = PaymentOrder(
        user_id=user.id,
        external_order_id=_external_order_id(),
        amount_satang=amount_satang,
        mode_slug=mode_slug,
        source_type=source_type,
        status=PaymentStatus.pending,
        is_test=settings.payment_provider != "omise" or not settings.omise_secret_key,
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
            source_type=source_type,
            token=token,
            return_uri=f"{settings.public_base_url}/payments/return/{order.id}",
        )
    )
    order.omise_charge_id = charge.charge_id
    if charge.paid:
        order.status = PaymentStatus.successful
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
    db.commit()
    return ent


def verify_and_finalize(db: Session, order_id: uuid.UUID) -> PaymentOrder:
    order = db.get(PaymentOrder, order_id)
    if not order or not order.omise_charge_id:
        raise PaymentError("order_not_found")
    if order.status == PaymentStatus.successful:
        return order
    provider = get_payment_provider()
    charge = provider.retrieve_charge(order.omise_charge_id)
    if charge.paid:
        order.status = PaymentStatus.successful
        _grant_entitlement(db, order)
    elif charge.status in ("failed", "expired"):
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
        charge_id = data.get("id") or (data.get("object") == "charge" and data.get("id"))
    if not charge_id and isinstance(payload.get("key"), str):
        charge_id = payload.get("data", {}).get("id")
    if charge_id:
        order = db.scalar(select(PaymentOrder).where(PaymentOrder.omise_charge_id == charge_id))
        if order:
            verify_and_finalize(db, order.id)
    db.commit()
    return True


def reconcile_pending(db: Session) -> int:
    pending = db.scalars(select(PaymentOrder).where(PaymentOrder.status == PaymentStatus.pending)).all()
    count = 0
    for order in pending:
        if order.omise_charge_id and isinstance(get_payment_provider(), OmiseMockProvider):
            OmiseMockProvider.mark_paid(order.omise_charge_id)
        verify_and_finalize(db, order.id)
        count += 1
    return count