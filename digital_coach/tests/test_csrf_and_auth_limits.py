import os

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models import User
from app.services.auth import sign_session
from app.services.csrf import generate_csrf_token
from tests.conftest import TestingSessionLocal, csrf_for_user, grant_consent


@pytest.fixture
def csrf_client(db_session, monkeypatch):
    monkeypatch.setenv("CSRF_PROTECT", "true")
    get_settings.cache_clear()
    import app.dependencies as deps

    cfg = get_settings()
    cfg.csrf_protect = True
    monkeypatch.setattr(deps, "settings", cfg)

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    monkeypatch.delenv("CSRF_PROTECT", raising=False)
    get_settings.cache_clear()


def test_csrf_missing_rejected(csrf_client, db_session):
    user = User(email="csrf1@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    grant_consent(user, db_session)
    csrf_client.cookies.set("dc_session", sign_session(str(user.id)))
    r = csrf_client.post(
        "/auth/magic-link",
        data={"email": "csrf1@example.com", "locale": "en"},
        follow_redirects=False,
    )
    assert r.status_code == 403


def test_csrf_cross_session_token_rejected(csrf_client, db_session):
    u1 = User(email="a@example.com", locale="en")
    u2 = User(email="b@example.com", locale="en")
    db_session.add_all([u1, u2])
    db_session.commit()
    grant_consent(u1, db_session)
    csrf_client.cookies.set("dc_session", sign_session(str(u1.id)))
    bad = generate_csrf_token(str(u2.id))
    r = csrf_client.post(
        "/auth/magic-link",
        data={"email": "a@example.com", "locale": "en", "csrf_token": bad},
        follow_redirects=False,
    )
    assert r.status_code == 403


def test_csrf_valid_token_accepted(csrf_client, db_session):
    user = User(email="ok@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    csrf_client.cookies.set("dc_session", sign_session(str(user.id)))
    r = csrf_client.post(
        "/auth/magic-link",
        data={"email": "ok@example.com", "locale": "en", "csrf_token": csrf_for_user(user)},
        follow_redirects=False,
    )
    assert r.status_code == 303


def test_magic_link_rate_limited(db_session):
    from app.services.auth import issue_magic_link

    email = "rate@example.com"
    for _ in range(10):
        assert issue_magic_link(db_session, email, ip="1.2.3.4")
    assert not issue_magic_link(db_session, email, ip="1.2.3.4")