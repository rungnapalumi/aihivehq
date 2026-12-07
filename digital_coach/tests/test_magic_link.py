from datetime import datetime, timedelta, timezone

from app.models import MagicLinkToken, User
from app.services.auth import _hash_token, issue_magic_link, verify_magic_link


def test_magic_link_single_use(db_session):
    raw = "test-token-value"
    db_session.add(
        MagicLinkToken(
            email="ml@example.com",
            token_hash=_hash_token(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
    )
    db_session.commit()
    assert verify_magic_link(db_session, raw) is not None
    assert verify_magic_link(db_session, raw) is None


def test_expired_magic_link_rejected(db_session):
    raw = "expired-token"
    db_session.add(
        MagicLinkToken(
            email="exp@example.com",
            token_hash=_hash_token(raw),
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
    )
    db_session.commit()
    assert verify_magic_link(db_session, raw) is None


def test_issue_magic_link_uses_email_sender(db_session, tmp_path, monkeypatch):
    monkeypatch.setenv("EMAIL_SENDER", "file")
    from app.paths import LOCAL_DATA_DIR

    assert issue_magic_link(db_session, "outbox@example.com") is True