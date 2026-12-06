import os
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://coach:coach@localhost:5432/digital_coach")
os.environ.setdefault("SECRET_KEY", "qa-stage27-synthetic-secret-key-32bytes-min")
os.environ.setdefault("AI_PROVIDER", "mock")
os.environ.setdefault("PAYMENT_PROVIDER", "omise_mock")
os.environ.setdefault("EMAIL_SENDER", "file")
os.environ.setdefault("PUBLIC_BASE_URL", "http://test")
os.environ.setdefault("ADMIN_EMAILS", "ceo@example.com")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("CSRF_PROTECT", "false")
os.environ.setdefault("USE_CREATE_ALL_BOOTSTRAP", "true")
os.environ.setdefault("MESSAGE_ENCRYPTION_KEY", "qa-stage27-memory-enc-key-32bytes-min!!")
os.environ["OPENAI_API_KEY"] = ""
os.environ["OMISE_SECRET_KEY"] = ""

_BLOCKED_PROVIDER_KEYS = ("OPENAI_API_KEY", "OMISE_SECRET_KEY", "OMISE_PUBLIC_KEY")

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models import Base, Entitlement, SpendBudget, User
from app.services.auth import sign_session
from app.services.csrf import generate_csrf_token
from app.services.payments import create_checkout_order, simulate_mock_payment
from sqlalchemy import select

get_settings.cache_clear()


def pytest_configure(config):
    config.addinivalue_line("markers", "no_db_reset: skip autouse database reset for migration tests")
    for key in _BLOCKED_PROVIDER_KEYS:
        if os.environ.get(key, "").strip():
            raise pytest.UsageError(
                f"{key} must be unset for digital_coach tests (use demo/mock providers). "
                f"Run: env -u {key} ... pytest"
            )
    if os.environ.get("DC_TEST_SCHEMA") == "alembic":
        os.environ["USE_CREATE_ALL_BOOTSTRAP"] = "false"

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


@pytest.fixture(autouse=True)
def reset_db(request):
    if request.node.get_closest_marker("no_db_reset"):
        yield
        return
    if os.environ.get("DC_TEST_SCHEMA") == "alembic":
        with engine.begin() as conn:
            conn.execute(
                __import__("sqlalchemy").text(
                    "TRUNCATE spend_reservations, ai_usage_logs, coaching_messages, coaching_sessions, "
                    "entitlements, payment_orders, payment_webhook_events, analytics_events, "
                    "magic_link_tokens, auth_rate_limits, users RESTART IDENTITY CASCADE"
                )
            )
            conn.execute(
                __import__("sqlalchemy").text(
                    "INSERT INTO spend_budgets (id, cumulative_spend_usd) VALUES (1, 0) "
                    "ON CONFLICT (id) DO UPDATE SET cumulative_spend_usd = 0"
                )
            )
        yield
        return
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        db.add(SpendBudget(id=1, cumulative_spend_usd=0.0))
        db.commit()
    yield


@pytest.fixture
def db_session():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def grant_consent(user: User, db_session) -> None:
    now = datetime.now(timezone.utc)
    user.privacy_consent_at = now
    user.ai_disclosure_consent_at = now
    db_session.commit()


def csrf_for_user(user: User | None) -> str:
    sid = str(user.id) if user else "anon"
    return generate_csrf_token(sid)


def paid_entitlement_for(db_session, user: User, mode_slug: str = "professional") -> Entitlement:
    order = create_checkout_order(db_session, user, mode_slug, source_type="promptpay")
    simulate_mock_payment(db_session, order.id, user.id)
    ent = db_session.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    assert ent is not None
    return ent


@pytest.fixture
def user(db_session):
    u = User(email="user@example.com", locale="en", privacy_consent_at=None)
    db_session.add(u)
    db_session.commit()
    return u


@pytest.fixture
def auth_client(client, user, db_session):
    grant_consent(user, db_session)
    client.cookies.set("dc_session", sign_session(str(user.id)))
    return client


@pytest.fixture
def admin_client(client, db_session):
    admin = User(email="ceo@example.com", locale="en")
    db_session.add(admin)
    db_session.commit()
    grant_consent(admin, db_session)
    client.cookies.set("dc_session", sign_session(str(admin.id)))
    return client