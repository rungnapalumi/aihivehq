import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from app.templating import templates
from sqlalchemy import select

from app.config import settings
from app.dependencies import DbDep, get_locale, require_user
from app.i18n import t
from app.models import Entitlement, PaymentOrder, User
from app.services.analytics import track_event
from app.services.payments import PaymentError, create_checkout_order, reconcile_pending, verify_and_finalize

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get("/checkout/{mode_slug}", response_class=HTMLResponse)
def checkout_page(
    mode_slug: str,
    request: Request,
    db: DbDep,
    user: User = Depends(require_user),
):
    locale = get_locale(request, user)
    if not user.privacy_consent_at:
        return RedirectResponse(url="/consent", status_code=303)
    track_event(db, "checkout_started", user_id=user.id, properties={"mode": mode_slug})
    return templates.TemplateResponse(
        request,
        "checkout.html",
        {
            "user": user,
            "locale": locale,
            "t": lambda k: t(locale, k),
            "mode_slug": mode_slug,
            "price_thb": settings.product_price_thb,
            "omise_public_key": settings.omise_public_key or "pkey_test_placeholder",
        },
    )


@router.post("/checkout/{mode_slug}")
def checkout_submit(
    mode_slug: str,
    db: DbDep,
    user: User = Depends(require_user),
    source_type: str = Form("promptpay"),
    omise_token: str | None = Form(None),
    utm_channel: str | None = Form(None),
):
    try:
        order = create_checkout_order(
            db,
            user,
            mode_slug,
            source_type=source_type,
            token=omise_token or None,
            utm_channel=utm_channel,
        )
    except PaymentError as exc:
        track_event(db, "payment_failed", user_id=user.id, properties={"reason": str(exc)})
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if order.status.value == "successful":
        track_event(db, "payment_succeeded", user_id=user.id, properties={"order_id": str(order.id)})
        return RedirectResponse(url=f"/payments/confirmation/{order.id}", status_code=303)
    track_event(db, "payment_pending", user_id=user.id, properties={"order_id": str(order.id)})
    return RedirectResponse(url=f"/payments/return/{order.id}", status_code=303)


@router.get("/return/{order_id}", response_class=HTMLResponse)
def payment_return(order_id: uuid.UUID, request: Request, db: DbDep, user: User = Depends(require_user)):
    reconcile_pending(db)
    order = verify_and_finalize(db, order_id)
    locale = get_locale(request, user)
    if order.status.value == "successful":
        track_event(db, "payment_succeeded", user_id=user.id, properties={"order_id": str(order.id)})
        return RedirectResponse(url=f"/payments/confirmation/{order.id}", status_code=303)
    return templates.TemplateResponse(
        request,
        "payment_pending.html",
        {"user": user, "locale": locale, "t": lambda k: t(locale, k), "order": order},
    )


@router.get("/confirmation/{order_id}", response_class=HTMLResponse)
def confirmation(
    order_id: uuid.UUID,
    request: Request,
    db: DbDep,
    user: User = Depends(require_user),
):
    order = db.scalar(select(PaymentOrder).where(PaymentOrder.id == order_id, PaymentOrder.user_id == user.id))
    if not order:
        raise HTTPException(status_code=404)
    ent = db.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    locale = get_locale(request, user)
    return templates.TemplateResponse(
        request,
        "payment_confirmation.html",
        {
            "user": user,
            "locale": locale,
            "t": lambda k: t(locale, k),
            "order": order,
            "entitlement_id": ent.id if ent else None,
        },
    )