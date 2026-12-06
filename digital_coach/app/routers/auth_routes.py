from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from app.dependencies import DbDep, get_locale
from app.services.analytics import track_event
from app.services.auth import issue_magic_link, sign_session, verify_magic_link

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/magic-link")
def send_magic_link(
    request: Request,
    db: DbDep,
    email: str = Form(...),
    locale: str = Form("en"),
):
    issue_magic_link(db, email)
    track_event(db, "sign_in_requested", properties={"locale": locale})
    return RedirectResponse(url="/sign-in?sent=1", status_code=303)


@router.get("/verify")
def verify(token: str, db: DbDep):
    user = verify_magic_link(db, raw_token=token)
    if not user:
        return RedirectResponse(url="/sign-in?error=1", status_code=303)
    user.privacy_consent_at = user.privacy_consent_at or datetime.now(timezone.utc)
    db.commit()
    resp = RedirectResponse(url="/modes", status_code=303)
    resp.set_cookie("dc_session", sign_session(str(user.id)), httponly=True, samesite="lax")
    return resp