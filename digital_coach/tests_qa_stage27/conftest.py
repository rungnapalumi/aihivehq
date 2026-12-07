"""Stage 2.7 public QA acceptance suite — shared bootstrap (Agent A, Independent QA).

Install location in the repo: digital_coach/tests_qa_stage27/
Run:  cd digital_coach && python -m pytest -q tests_qa_stage27

DO NOT EDIT OR WEAKEN. If you believe a test or assertion is wrong, flag it to QA
(see DEVELOPER_BRIEF.md); do not change it.

Environment knobs (all optional):
  QA_DATABASE_URL   PostgreSQL URL for a DISPOSABLE database (default dc_qa27 on localhost).
                    The database is DROPPED and recreated at session start.
  QA_SCHEMA_MODE    "alembic" (default) builds the schema with `python -m alembic upgrade head`;
                    "create_all" uses SQLAlchemy metadata (diagnostic only, not acceptance).
  QA_RESULTS_DIR    where per-gate metric JSON files are written (default /tmp/qa27_results).
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

QA_DIR = Path(__file__).absolute().parent
APP_DIR = QA_DIR.parent  # digital_coach/

_DEFAULT_URL = "postgresql+psycopg://coach:coach@localhost:5432/dc_qa27"
QA_DATABASE_URL = os.environ.get("QA_DATABASE_URL", _DEFAULT_URL)

# A synthetic, throwaway Fernet key generated per run (never a real secret).
try:
    from cryptography.fernet import Fernet

    _ENC_KEY = Fernet.generate_key().decode()
except Exception:  # pragma: no cover
    _ENC_KEY = ""

QA_ENV = {
    "APP_ENV": "test",
    "DATABASE_URL": QA_DATABASE_URL,
    "SECRET_KEY": "qa-stage27-synthetic-secret-key-0123456789abcdef",
    "AI_PROVIDER": "mock",
    "PAYMENT_PROVIDER": "omise_mock",
    "EMAIL_SENDER": "file",
    "PUBLIC_BASE_URL": "http://testserver",
    "ADMIN_EMAILS": "qa-admin@example.test",
    "CSRF_PROTECT": "false",
    "USE_CREATE_ALL_BOOTSTRAP": "false",
    "ALLOW_DEV_PAYMENT_SIMULATION": "true",
    "OPENAI_API_KEY": "",
    "OMISE_SECRET_KEY": "",
    "OMISE_PUBLIC_KEY": "",
    "MESSAGE_ENCRYPTION_KEY": _ENC_KEY,
}
# Force (not setdefault) so a developer DATABASE_URL is never touched by this suite.
os.environ.update(QA_ENV)

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402


def _admin_url() -> str:
    return make_url(QA_DATABASE_URL).set(database="postgres").render_as_string(hide_password=False)


def recreate_database(url: str) -> None:
    """Drop and recreate a disposable database (used for the QA DB and migration DBs)."""
    name = make_url(url).database
    assert name and name not in ("postgres", "digital_coach"), "refusing to drop a non-disposable database"
    eng = create_engine(_admin_url(), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with eng.connect() as c:
        c.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=:d AND pid<>pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
    eng.dispose()


def drop_database(url: str) -> None:
    name = make_url(url).database
    assert name and name not in ("postgres", "digital_coach")
    eng = create_engine(_admin_url(), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with eng.connect() as c:
        c.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=:d AND pid<>pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
    eng.dispose()


def run_alembic(args: list[str], url: str, timeout: int = 180) -> subprocess.CompletedProcess:
    """Run Alembic with the ACTIVE interpreter (sys.executable), never a system python3."""
    env = dict(os.environ, DATABASE_URL=url, PYTHONPATH=str(APP_DIR))
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=str(APP_DIR), env=env,
                          capture_output=True, text=True, timeout=timeout)


def pytest_configure(config):
    config.addinivalue_line("markers", "h1: H1 safety gate")
    config.addinivalue_line("markers", "h2: H2 payment gate")
    config.addinivalue_line("markers", "h3: H3 financial-control gate")
    config.addinivalue_line("markers", "h4: H4 memory gate")
    config.addinivalue_line("markers", "h5: H5 migration gate")
    config.addinivalue_line("markers", "h6: H6 security/governance gate")
    config.addinivalue_line("markers", "contract: interface contract required by the acceptance criteria")
    config.addinivalue_line("markers", "regression_guard: expected to pass on baseline; guards against regressions")
    config.addinivalue_line("markers", "qa_slow: slow (runs a subprocess suite)")


@pytest.fixture(scope="session", autouse=True)
def qa_database():
    recreate_database(QA_DATABASE_URL)
    mode = os.environ.get("QA_SCHEMA_MODE", "alembic")
    if mode == "alembic":
        r = run_alembic(["upgrade", "head"], QA_DATABASE_URL)
        if r.returncode != 0:
            pytest.exit("alembic upgrade head failed on a fresh database:\n" + r.stdout[-3000:] + r.stderr[-3000:], 2)
    else:
        from app.models import Base

        eng = create_engine(QA_DATABASE_URL, poolclass=NullPool)
        Base.metadata.create_all(eng)
        eng.dispose()
    yield QA_DATABASE_URL


_TRUNCATE_ENGINE = None


def _truncate_all():
    global _TRUNCATE_ENGINE
    if _TRUNCATE_ENGINE is None:
        _TRUNCATE_ENGINE = create_engine(QA_DATABASE_URL, poolclass=NullPool)
    with _TRUNCATE_ENGINE.begin() as c:
        names = [r[0] for r in c.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"))]
        if names:
            c.execute(text("TRUNCATE " + ", ".join(f'"{n}"' for n in names) + " RESTART IDENTITY CASCADE"))


_ORIG_CONNECT = socket.socket.connect
_ORIG_CONNECT_EX = socket.socket.connect_ex
_LOCAL = {"127.0.0.1", "::1", "localhost", "0.0.0.0"}


def _guarded(orig):
    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            host = address[0] if isinstance(address, tuple) else address
            if host not in _LOCAL:
                raise ConnectionRefusedError(f"QA network guard: external connection to {host!r} blocked (THB 0, no external calls)")
        return orig(self, address)
    return connect


@pytest.fixture(autouse=True)
def qa_isolation(qa_database, monkeypatch):
    """Per-test: block external network, wipe data, reset in-memory provider overrides."""
    monkeypatch.setattr(socket.socket, "connect", _guarded(_ORIG_CONNECT))
    monkeypatch.setattr(socket.socket, "connect_ex", _guarded(_ORIG_CONNECT_EX))
    _truncate_all()
    from app.database import init_db

    init_db()  # seeds the singleton spend budget row (idempotent)
    try:
        from app.services import omise_client

        store = getattr(omise_client, "_MOCK_STORE", None)
        if store is not None and hasattr(store, "charges"):
            store.charges.clear()
    except Exception:
        pass
    from tests_qa_stage27 import qa_support

    qa_support.reset_overrides()
    yield
    qa_support.reset_overrides()
