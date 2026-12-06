from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from app.dependencies import DbDep, verify_csrf
from app.services.analytics import track_event
from app.services.auth import issue_magic_link, set_session_cookie, verify_magic_link

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/magic-link")
def send_magic_link(
    request: Request,
    db: DbDep,
    email: str = Form(...),
    locale: str = Form("en"),
    _: None = Depends(verify_csrf),
):
    ip = request.client.host if request.client else None
    issue_magic_link(db, email, ip=ip)
    track_event(db, "sign_in_requested", properties={"locale": locale})
    return RedirectResponse(url="/sign-in?sent=1", status_code=303)


@router.get("/verify")
def verify(token: str, db: DbDep):
    user = verify_magic_link(db, raw_token=token)
    if not user:
        return RedirectResponse(url="/sign-in?error=1", status_code=303)
    resp = RedirectResponse(url="/disclosures", status_code=303)
    set_session_cookie(resp, str(user.id))
    return resp