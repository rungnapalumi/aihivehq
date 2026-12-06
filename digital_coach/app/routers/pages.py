from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from app.templating import templates
from sqlalchemy import select

from app.dependencies import DbDep, get_current_user, get_locale
from app.i18n import t
from app.modes import COACHING_MODES
from app.models import Entitlement
from app.services.analytics import ga4_snippet, track_event

router = APIRouter(tags=["pages"])


def _ctx(user, locale: str, **extra):
    return {
        "user": user,
        "locale": locale,
        "t": lambda k: t(locale, k),
        "modes": list(COACHING_MODES.values()),
        "ga4": ga4_snippet(),
        **extra,
    }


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


@router.get("/account", response_class=HTMLResponse)
def account(request: Request, db: DbDep, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    ents = []
    if user:
        ents = db.scalars(select(Entitlement).where(Entitlement.user_id == user.id)).all()
    return templates.TemplateResponse(request, "account.html", _ctx(user, locale, entitlements=ents))


@router.get("/consent", response_class=HTMLResponse)
def consent(request: Request, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    return templates.TemplateResponse(request, "consent.html", _ctx(user, locale))


@router.post("/consent")
def accept_consent(db: DbDep, user=Depends(get_current_user)):
    from datetime import datetime, timezone

    if user:
        user.privacy_consent_at = datetime.now(timezone.utc)
        db.commit()
    return RedirectResponse(url="/modes", status_code=303)


@router.post("/account/export")
def export_account(db: DbDep, user=Depends(get_current_user)):
    from fastapi.responses import JSONResponse

    from app.dependencies import require_user
    from app.services.account import export_user_data

    if not user:
        raise HTTPException(status_code=401)
    return JSONResponse(export_user_data(db, user.id))


@router.post("/account/delete")
def delete_account(db: DbDep, user=Depends(get_current_user)):
    from fastapi import HTTPException
    from fastapi.responses import RedirectResponse

    from app.services.account import delete_user_account

    if not user:
        raise HTTPException(status_code=401)
    delete_user_account(db, user.id)
    resp = RedirectResponse(url="/", status_code=303)
    resp.delete_cookie("dc_session")
    return resp