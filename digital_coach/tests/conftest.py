import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://coach:coach@localhost:5432/digital_coach")
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("AI_PROVIDER", "mock")
os.environ.setdefault("PAYMENT_PROVIDER", "omise_mock")
os.environ.setdefault("PUBLIC_BASE_URL", "http://test")
os.environ.setdefault("ADMIN_EMAILS", "ceo@example.com")

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models import Base, SpendBudget, User
from app.services.auth import sign_session

get_settings.cache_clear()

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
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


@pytest.fixture
def user(db_session):
    u = User(email="user@example.com", locale="en", privacy_consent_at=None)
    db_session.add(u)
    db_session.commit()
    return u


@pytest.fixture
def auth_client(client, user):
    client.cookies.set("dc_session", sign_session(str(user.id)))
    return client


@pytest.fixture
def admin_client(client, db_session):
    admin = User(email="ceo@example.com", locale="en")
    db_session.add(admin)
    db_session.commit()
    client.cookies.set("dc_session", sign_session(str(admin.id)))
    return client