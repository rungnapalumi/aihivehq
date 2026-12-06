import uuid
from typing import Annotated

from fastapi import Cookie, Depends, Form, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User
from app.services.analytics import ga4_snippet_for_user
from app.services.auth import read_session
from app.services.csrf import generate_csrf_token, validate_csrf_token

DbDep = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbDep,
    session_cookie: Annotated[str | None, Cookie(alias="dc_session")] = None,
) -> User | None:
    uid = read_session(session_cookie)
    if not uid:
        return None
    try:
        user_uuid = uuid.UUID(uid)
    except ValueError:
        return None
    return db.get(User, user_uuid)


def require_user(user: Annotated[User | None, Depends(get_current_user)]) -> User:
    if not user:
        raise HTTPException(status_code=401, detail="authentication_required")
    return user


def require_admin(user: Annotated[User, Depends(require_user)]) -> User:
    if user.email.lower() not in settings.admin_email_set():
        raise HTTPException(status_code=403, detail="admin_only")
    return user


def get_locale(request: Request, user: User | None = None) -> str:
    if user and user.locale:
        return user.locale
    q = request.query_params.get("lang")
    if q in ("en", "th"):
        return q
    accept = request.headers.get("accept-language", "en")
    return "th" if accept.lower().startswith("th") else "en"


def template_extras(user: User | None = None) -> dict:
    sid = str(user.id) if user else "anon"
    return {
        "csrf_token": generate_csrf_token(sid),
        "mock_banner": settings.show_mock_banner(),
        "ga4": ga4_snippet_for_user(user),
    }


def verify_csrf(
    csrf_token: Annotated[str | None, Form(alias="csrf_token")] = None,
) -> None:
    if not settings.csrf_protect:
        return
    if not validate_csrf_token(csrf_token):
        raise HTTPException(status_code=403, detail="csrf_failed")