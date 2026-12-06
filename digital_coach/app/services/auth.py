import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AuthRateLimit, MagicLinkToken, User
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


def _bump_limit(db: Session, key: str, limit: int) -> bool:
    now = datetime.now(timezone.utc)
    row = db.scalar(select(AuthRateLimit).where(AuthRateLimit.key == key).with_for_update())
    if row and row.window_start > now - timedelta(hours=1):
        if row.attempt_count >= limit:
            return False
        row.attempt_count += 1
    else:
        db.merge(AuthRateLimit(key=key, attempt_count=1, window_start=now))
    return True


def _check_rate_limit(db: Session, email: str, ip: str | None) -> bool:
    account_key = f"acct:{email.strip().lower()}"
    ip_key = f"ip:{ip or 'unknown'}"
    if not _bump_limit(db, account_key, settings.auth_rate_limit_per_account_per_hour):
        db.commit()
        return False
    if not _bump_limit(db, ip_key, settings.auth_rate_limit_per_ip_per_hour):
        db.commit()
        return False
    db.commit()
    return True


def issue_magic_link(db: Session, email: str, ip: str | None = None) -> bool:
    normalized = email.strip().lower()
    if not _check_rate_limit(db, normalized, ip):
        return False
    raw = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    token = MagicLinkToken(
        email=normalized,
        token_hash=_hash_token(raw),
        expires_at=now + timedelta(minutes=30),
    )
    db.add(token)
    db.commit()
    link = f"{settings.public_base_url}/auth/verify?token={raw}"
    get_email_sender().send_magic_link(normalized, link)
    return True


def verify_magic_link(db: Session, raw_token: str) -> User | None:
    token_hash = _hash_token(raw_token)
    now = datetime.now(timezone.utc)
    stmt = (
        update(MagicLinkToken)
        .where(
            MagicLinkToken.token_hash == token_hash,
            MagicLinkToken.used_at.is_(None),
            MagicLinkToken.expires_at >= now,
        )
        .values(used_at=now)
        .returning(MagicLinkToken.email)
    )
    result = db.execute(stmt).scalar_one_or_none()
    if not result:
        db.rollback()
        return None
    user = create_or_get_user(db, result)
    db.commit()
    return user


def sign_session(user_id: str) -> str:
    payload = {"uid": user_id, "exp": int((datetime.now(timezone.utc) + timedelta(seconds=settings.session_max_age_seconds)).timestamp())}
    return _serializer.dumps(payload)


def read_session(cookie: str | None) -> str | None:
    if not cookie:
        return None
    try:
        data = _serializer.loads(cookie)
        exp = data.get("exp")
        if exp and int(exp) < int(datetime.now(timezone.utc).timestamp()):
            return None
        return data.get("uid")
    except BadSignature:
        return None


def set_session_cookie(resp, user_id: str) -> None:
    resp.set_cookie(
        "dc_session",
        sign_session(user_id),
        httponly=True,
        secure=settings.cookie_secure or settings.is_secure_env(),
        samesite="lax",
        max_age=settings.session_max_age_seconds,
    )