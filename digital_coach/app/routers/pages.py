from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select

from app.dependencies import DbDep, get_current_user, get_locale, template_extras, verify_csrf
from app.i18n import t
from app.modes import COACHING_MODES
from app.models import CoachingSession, Entitlement, PaymentOrder
from app.services.account import delete_user_account, export_user_data
from app.services.analytics import track_event
from app.services.auth import set_session_cookie
from app.templating import templates

router = APIRouter(tags=["pages"])


def _ctx(user, locale: str, **extra):
    return {
        "user": user,
        "locale": locale,
        "t": lambda k: t(locale, k),
        "modes": list(COACHING_MODES.values()),
        **template_extras(user),
        **extra,
    }


def _has_required_consent(user) -> bool:
    return bool(user and user.privacy_consent_at and user.ai_disclosure_consent_at)


@router.get("/", response_class=HTMLResponse)
def landing(request: Request, db: DbDep, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    track_event(db, "visit", user_id=user.id if user else None)
    return templates.TemplateResponse(request, "landing.html", _ctx(user, locale))


@router.get("/modes", response_class=HTMLResponse)
def modes(request: Request, db: DbDep, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    return templates.TemplateResponse(request, "modes.html", _ctx(user, locale))


@router.get("/sign-in", response_class=HTMLResponse)
def sign_in(request: Request, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    return templates.TemplateResponse(request, "sign_in.html", _ctx(user, locale))


@router.get("/disclosures", response_class=HTMLResponse)
def disclosures(request: Request, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    return templates.TemplateResponse(request, "disclosures.html", _ctx(user, locale))


@router.get("/consent", response_class=HTMLResponse)
def consent_page(request: Request, user=Depends(get_current_user)):
    if not user:
        return RedirectResponse(url="/sign-in", status_code=303)
    locale = get_locale(request, user)
    return templates.TemplateResponse(request, "consent.html", _ctx(user, locale))


@router.post("/consent")
def accept_consent(
    db: DbDep,
    user=Depends(get_current_user),
    privacy_ack: str = Form(""),
    ai_disclosure_ack: str = Form(""),
    analytics_opt_in: str = Form(""),
    _: None = Depends(verify_csrf),
):
    if not user:
        raise HTTPException(status_code=401)
    if privacy_ack != "on" or ai_disclosure_ack != "on":
        return RedirectResponse(url="/consent?error=required", status_code=303)
    now = datetime.now(timezone.utc)
    user.privacy_consent_at = now
    user.ai_disclosure_consent_at = now
    if analytics_opt_in == "on":
        user.analytics_consent_at = now
    db.commit()
    return RedirectResponse(url="/modes", status_code=303)


@router.get("/account", response_class=HTMLResponse)
def account(request: Request, db: DbDep, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    ents, sessions, orders = [], [], []
    if user:
        ents = db.scalars(select(Entitlement).where(Entitlement.user_id == user.id)).all()
        sessions = db.scalars(select(CoachingSession).where(CoachingSession.user_id == user.id)).all()
        orders = db.scalars(select(PaymentOrder).where(PaymentOrder.user_id == user.id)).all()
    return templates.TemplateResponse(
        request, "account.html", _ctx(user, locale, entitlements=ents, sessions=sessions, orders=orders)
    )


@router.post("/account/export")
def export_account(db: DbDep, user=Depends(get_current_user), _: None = Depends(verify_csrf)):
    if not user:
        raise HTTPException(status_code=401)
    return JSONResponse(export_user_data(db, user.id))


@router.post("/account/delete")
def delete_account(db: DbDep, user=Depends(get_current_user), _: None = Depends(verify_csrf)):
    if not user:
        raise HTTPException(status_code=401)
    delete_user_account(db, user.id)
    resp = RedirectResponse(url="/", status_code=303)
    resp.delete_cookie("dc_session")
    return resp