import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select

from app.config import settings
from app.dependencies import DbDep, get_locale, require_user, template_extras, verify_csrf
from app.i18n import t
from app.models import Entitlement, PaymentOrder, User
from app.services.analytics import track_event
from app.services.payments import PaymentError, create_checkout_order, simulate_mock_payment, verify_and_finalize
from app.templating import templates

router = APIRouter(prefix="/payments", tags=["payments"])


def _consent_ok(user: User) -> bool:
    return bool(user.privacy_consent_at and user.ai_disclosure_consent_at)


@router.get("/checkout/{mode_slug}", response_class=HTMLResponse)
def checkout_page(
    mode_slug: str,
    request: Request,
    db: DbDep,
    user: User = Depends(require_user),
):
    locale = get_locale(request, user)
    if not _consent_ok(user):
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
            "payment_provider": settings.payment_provider,
            **template_extras(user),
        },
    )


@router.post("/checkout/{mode_slug}")
def checkout_submit(
    mode_slug: str,
    db: DbDep,
    user: User = Depends(require_user),
    source_type: str = Form("promptpay"),
    utm_channel: str | None = Form(None),
    _: None = Depends(verify_csrf),
):
    if not _consent_ok(user):
        raise HTTPException(status_code=403, detail="consent_required")
    try:
        order = create_checkout_order(
            db,
            user,
            mode_slug,
            source_type=source_type,
            token=None,
            utm_channel=utm_channel,
        )
    except PaymentError as exc:
        track_event(db, "payment_failed", user_id=user.id, properties={"reason": str(exc)})
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if order.status.value == "successful":
        track_event(db, "payment_succeeded", user_id=user.id, properties={"order_id": str(order.id)})
        return RedirectResponse(url=f"/payments/confirmation/{order.id}", status_code=303)
    track_event(db, "payment_pending", user_id=user.id, properties={"order_id": str(order.id)})
    return RedirectResponse(url=f"/payments/promptpay/{order.id}", status_code=303)


@router.get("/promptpay/{order_id}", response_class=HTMLResponse)
def promptpay_page(order_id: uuid.UUID, request: Request, db: DbDep, user: User = Depends(require_user)):
    order = db.scalar(select(PaymentOrder).where(PaymentOrder.id == order_id, PaymentOrder.user_id == user.id))
    if not order:
        raise HTTPException(status_code=404)
    locale = get_locale(request, user)
    return templates.TemplateResponse(
        request,
        "payment_promptpay.html",
        {
            "user": user,
            "locale": locale,
            "t": lambda k: t(locale, k),
            "order": order,
            "allow_payment_simulation": settings.allow_dev_payment_simulation and settings.is_dev_env(),
            **template_extras(user),
        },
    )


@router.get("/status/{order_id}")
def payment_status(order_id: uuid.UUID, db: DbDep, user: User = Depends(require_user)):
    try:
        order = verify_and_finalize(db, order_id, user_id=user.id)
    except PaymentError as exc:
        code = 400
        if str(exc) == "forbidden":
            code = 403
        elif str(exc) == "order_not_found":
            code = 404
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="payment_verify_failed") from exc
    return {"status": order.status.value, "order_id": str(order.id)}


@router.post("/promptpay/{order_id}/simulate")
def simulate_payment(order_id: uuid.UUID, db: DbDep, user: User = Depends(require_user), _: None = Depends(verify_csrf)):
    try:
        order = simulate_mock_payment(db, order_id, user.id)
    except PaymentError as exc:
        code = 403 if str(exc) == "forbidden" else (404 if str(exc) == "order_not_found" else 400)
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    return RedirectResponse(url=f"/payments/confirmation/{order.id}", status_code=303)


@router.get("/return/{order_id}", response_class=HTMLResponse)
def payment_return(order_id: uuid.UUID, request: Request, db: DbDep, user: User = Depends(require_user)):
    try:
        order = verify_and_finalize(db, order_id, user_id=user.id)
    except PaymentError:
        return RedirectResponse(url=f"/payments/promptpay/{order_id}?error=verify", status_code=303)
    if order.status.value == "successful":
        return RedirectResponse(url=f"/payments/confirmation/{order.id}", status_code=303)
    return RedirectResponse(url=f"/payments/promptpay/{order_id}", status_code=303)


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
            **template_extras(user),
        },
    )