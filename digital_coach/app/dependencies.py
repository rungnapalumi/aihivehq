import uuid
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User
from app.services.auth import read_session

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