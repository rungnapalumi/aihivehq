import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import MagicLinkToken, User
from app.services.email_sender import get_email_sender

_serializer = URLSafeSerializer(settings.secret_key, salt="session")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_or_get_user(db: Session, email: str, locale: str = "en") -> User:
    normalized = email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized))
    if user:
        return user
    user = User(email=normalized, locale=locale)
    db.add(user)
    db.flush()
    return user


def issue_magic_link(db: Session, email: str) -> str:
    raw = secrets.token_urlsafe(32)
    token = MagicLinkToken(
        email=email.strip().lower(),
        token_hash=_hash_token(raw),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    db.add(token)
    db.commit()
    link = f"{settings.public_base_url}/auth/verify?token={raw}"
    get_email_sender().send_magic_link(email, link)
    return link


def verify_magic_link(db: Session, raw_token: str) -> User | None:
    token_hash = _hash_token(raw_token)
    row = db.scalar(select(MagicLinkToken).where(MagicLinkToken.token_hash == token_hash))
    if not row or row.used_at:
        return None
    if row.expires_at < datetime.now(timezone.utc):
        return None
    row.used_at = datetime.now(timezone.utc)
    user = create_or_get_user(db, row.email)
    db.commit()
    return user


def sign_session(user_id: str) -> str:
    return _serializer.dumps({"uid": user_id})


def read_session(cookie: str | None) -> str | None:
    if not cookie:
        return None
    try:
        data = _serializer.loads(cookie)
        return data.get("uid")
    except BadSignature:
        return None