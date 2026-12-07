"""H5 — Database migration and persistence (PostgreSQL authoritative). Agent A public acceptance tests.

Uses disposable databases named dc_qa27_mig_* on the QA server; each is dropped afterwards.
Legacy fixtures are schema-only dumps of the real Stage 2 (3d8c185) and Stage 2.5 (58f9179) models
as created by SQLAlchemy create_all; all inserted records are synthetic.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from tests_qa_stage27 import qa_support as q
from tests_qa_stage27.conftest import APP_DIR, QA_DATABASE_URL, QA_DIR, drop_database, recreate_database, run_alembic

pytestmark = pytest.mark.h5
FIX = Path(__file__).absolute().parent / "fixtures"


@pytest.fixture
def mig_db(request):
    name = "dc_qa27_mig_" + uuid.uuid4().hex[:8]
    url = make_url(QA_DATABASE_URL).set(database=name).render_as_string(hide_password=False)
    recreate_database(url)
    yield url
    drop_database(url)


def _exec_sql(url, sql):
    eng = create_engine(url, poolclass=NullPool)
    with eng.begin() as c:
        c.exec_driver_sql(sql)
    eng.dispose()


def _scalar(url, sql, **p):
    eng = create_engine(url, poolclass=NullPool)
    with eng.connect() as c:
        v = c.execute(text(sql), p).scalar()
    eng.dispose()
    return v


def _cli(args, url, timeout=180):
    env = dict(os.environ, DATABASE_URL=url, PYTHONPATH=str(APP_DIR))
    return subprocess.run([sys.executable, "-m", "app.cli", *args], cwd=str(APP_DIR), env=env,
                          capture_output=True, text=True, timeout=timeout)


def _heads(url):
    r = run_alembic(["heads"], url)
    return {ln.split()[0] for ln in r.stdout.splitlines() if ln.strip()}


def _current(url):
    try:
        return {r for r in [_scalar(url, "SELECT version_num FROM alembic_version")] if r}
    except Exception:
        return set()


@pytest.mark.regression_guard
def test_fresh_database_upgrade_head(mig_db):
    r = run_alembic(["upgrade", "head"], mig_db)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _current(mig_db) == _heads(mig_db)


def test_alembic_check_reports_no_drift(mig_db):
    assert run_alembic(["upgrade", "head"], mig_db).returncode == 0
    r = run_alembic(["check"], mig_db)
    detail = (r.stdout + r.stderr)[-4000:]
    assert r.returncode == 0, f"alembic check reports drift between migrations and models:\n{detail}"


@pytest.mark.regression_guard
def test_downgrade_base_and_recover(mig_db):
    assert run_alembic(["upgrade", "head"], mig_db).returncode == 0
    r = run_alembic(["downgrade", "base"], mig_db)
    assert r.returncode == 0, r.stderr[-2000:]
    left = _scalar(mig_db, "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version'")
    assert left == 0, f"{left} tables survive downgrade to base"
    r = run_alembic(["upgrade", "head"], mig_db)
    assert r.returncode == 0, "re-upgrade after downgrade failed: " + r.stderr[-2000:]


U1, U2 = uuid.uuid4(), uuid.uuid4()
O1, O2 = uuid.uuid4(), uuid.uuid4()
E1 = uuid.uuid4()
S1 = uuid.uuid4()
M1, M2 = uuid.uuid4(), uuid.uuid4()
SYNTH_TEXT = "Synthetic legacy message: plan the Q1 team offsite in Rayong."


def _legacy_rows_sql():
    return textwrap.dedent(f"""
    INSERT INTO users (id, email, locale, privacy_consent_at) VALUES
      ('{U1}', 'legacy-a@example.test', 'en', now()), ('{U2}', 'legacy-b@example.test', 'th', now());
    INSERT INTO payment_orders (id, user_id, external_order_id, amount_satang, currency, source_type, status,
       omise_charge_id, is_test, mode_slug, provider) VALUES
      ('{O1}', '{U1}', 'aihive_legacy_a', 2900, 'THB', 'promptpay', 'successful', 'chrg_test_legacy_a', true, 'professional', 'omise'),
      ('{O2}', '{U2}', 'aihive_legacy_b', 2900, 'THB', 'promptpay', 'pending', 'chrg_test_legacy_b', true, 'life_orienteering', 'omise');
    INSERT INTO entitlements (id, user_id, payment_order_id, messages_total, messages_remaining, mode_slug) VALUES
      ('{E1}', '{U1}', '{O1}', 20, 18, 'professional');
    INSERT INTO coaching_sessions (id, user_id, entitlement_id, mode_slug, locale, finished_early, session_spend_usd) VALUES
      ('{S1}', '{U1}', '{E1}', 'professional', 'en', false, 0.0004);
    INSERT INTO coaching_messages (id, session_id, idempotency_key, role, user_text, assistant_text, status, credit_deducted) VALUES
      ('{M1}', '{S1}', 'legacy-k1', 'user', '{SYNTH_TEXT}', 'Synthetic reply one.', 'processed', true),
      ('{M2}', '{S1}', 'legacy-k2', 'user', 'Synthetic second message.', 'Synthetic reply two.', 'processed', true);
    INSERT INTO ai_usage_logs (id, session_id, call_type, model, prompt_tokens, completion_tokens, estimated_cost_usd) VALUES
      ('{uuid.uuid4()}', '{S1}', 'coach_reply', 'gpt-4o-mini', 120, 180, 0.0002);
    INSERT INTO spend_budgets (id, cumulative_spend_usd) VALUES (1, 0.0004);
    """)


LEGACY = {
    "stage2-unstamped": ("legacy_schema_stage2_3d8c185.sql", None),
    "stage25-unstamped": ("legacy_schema_stage25_58f9179.sql", None),
    "stage25-stamped-20251206_0001": ("legacy_schema_stage25_58f9179.sql", "20251206_0001"),
}


def _load_legacy(url, key, mutate=None):
    fname, stamp = LEGACY[key]
    _exec_sql(url, (FIX / fname).read_text())
    _exec_sql(url, _legacy_rows_sql())
    if mutate:
        _exec_sql(url, mutate)
    if stamp:
        _exec_sql(url, f"CREATE TABLE alembic_version (version_num varchar(32) NOT NULL PRIMARY KEY); "
                       f"INSERT INTO alembic_version VALUES ('{stamp}');")


@pytest.mark.contract
@pytest.mark.parametrize("key", list(LEGACY), ids=list(LEGACY))
def test_previous_schema_upgrade_preserves_records(key, mig_db):
    _load_legacy(mig_db, key)
    r = _cli(["upgrade-legacy"], mig_db)
    assert r.returncode == 0, f"documented legacy upgrade (python -m app.cli upgrade-legacy) failed:\n{(r.stdout + r.stderr)[-3000:]}"
    assert _current(mig_db) == _heads(mig_db), "legacy database not at Alembic head after upgrade"
    chk = run_alembic(["check"], mig_db)
    assert chk.returncode == 0, "upgraded legacy schema drifts from models:\n" + (chk.stdout + chk.stderr)[-3000:]
    counts = {t: _scalar(mig_db, f"SELECT count(*) FROM {t}") for t in
              ("users", "payment_orders", "entitlements", "coaching_sessions", "coaching_messages", "ai_usage_logs")}
    assert counts == {"users": 2, "payment_orders": 2, "entitlements": 1, "coaching_sessions": 1,
                      "coaching_messages": 2, "ai_usage_logs": 1}, counts
    assert _scalar(mig_db, "SELECT messages_remaining FROM entitlements WHERE id=:i", i=E1) == 18
    assert _scalar(mig_db, "SELECT status::text FROM payment_orders WHERE id=:i", i=O1) == "successful"
    assert _scalar(mig_db, "SELECT user_text FROM coaching_messages WHERE id=:i", i=M1) == SYNTH_TEXT
    assert abs(_scalar(mig_db, "SELECT cumulative_spend_usd FROM spend_budgets WHERE id=1") - 0.0004) < 1e-9


@pytest.mark.contract
def test_incompatible_schema_is_not_stamped(mig_db):
    _load_legacy(mig_db, "stage25-unstamped",
                 mutate="ALTER TABLE coaching_messages DROP CONSTRAINT IF EXISTS uq_session_idempotency; "
                        "ALTER TABLE coaching_messages DROP COLUMN idempotency_key;")
    h = _cli(["--help"], mig_db)
    assert "upgrade-legacy" in (h.stdout + h.stderr), "CONTRACT MISSING: python -m app.cli upgrade-legacy"
    r = _cli(["upgrade-legacy"], mig_db)
    assert r.returncode != 0, "an incompatible schema must be refused, not stamped"
    assert _current(mig_db) != _heads(mig_db), "incompatible schema was stamped to head"


@pytest.mark.regression_guard
def test_restart_persistence_across_processes(qa_database):
    writer = textwrap.dedent("""
        import asyncio, json, uuid
        from datetime import datetime, timezone
        from app.database import SessionLocal, init_db
        from app.models import User, Entitlement
        from app.services.payments import create_checkout_order, simulate_mock_payment
        from app.services.coaching import start_session, process_user_message
        from sqlalchemy import select
        init_db()
        db = SessionLocal()
        u = User(email=f"restart-{uuid.uuid4().hex[:8]}@example.test", locale="en",
                 privacy_consent_at=datetime.now(timezone.utc), ai_disclosure_consent_at=datetime.now(timezone.utc))
        db.add(u); db.commit()
        o = create_checkout_order(db, u, "professional"); simulate_mock_payment(db, o.id, u.id)
        ent = db.scalar(select(Entitlement).where(Entitlement.payment_order_id == o.id))
        s = start_session(db, u, ent)
        asyncio.run(process_user_message(db, s, "Synthetic restart probe: schedule the Udon Thani visit.", "restart-k1"))
        print(json.dumps({"user": str(u.id), "session": str(s.id), "ent": str(ent.id), "order": str(o.id)}))
    """)
    reader = textwrap.dedent("""
        import json, sys, uuid
        from app.database import SessionLocal
        from app.models import Entitlement, PaymentOrder
        from app.services.coaching import get_session_for_user
        ids = json.loads(sys.argv[1])
        db = SessionLocal()
        s = get_session_for_user(db, uuid.UUID(ids["session"]), uuid.UUID(ids["user"]))
        ent = db.get(Entitlement, uuid.UUID(ids["ent"])); o = db.get(PaymentOrder, uuid.UUID(ids["order"]))
        print(json.dumps({"texts": [m.user_text for m in s.messages], "remaining": ent.messages_remaining,
                          "status": o.status.value}))
    """)
    env = dict(os.environ, PYTHONPATH=str(APP_DIR))
    w = subprocess.run([sys.executable, "-c", writer], cwd=str(APP_DIR), env=env, capture_output=True, text=True, timeout=120)
    assert w.returncode == 0, w.stderr[-2000:]
    ids = w.stdout.strip().splitlines()[-1]
    r = subprocess.run([sys.executable, "-c", reader, ids], cwd=str(APP_DIR), env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert got["texts"] == ["Synthetic restart probe: schedule the Udon Thani visit."]
    assert got["remaining"] == 19 and got["status"] == "successful"
    stored = q.count("SELECT count(*) FROM coaching_messages WHERE user_text LIKE '%Udon Thani%'")
    assert stored == 0, "message text stored in plaintext despite MESSAGE_ENCRYPTION_KEY"


@pytest.mark.regression_guard
def test_retention_purge_preserves_payment_records():
    from app.services.retention import purge_old_conversations

    q.coaching_fixture()
    with q.engine().begin() as c:
        c.execute(text("UPDATE coaching_sessions SET updated_at = now() - interval '400 days'"))
    db = q.new_db()
    try:
        n = purge_old_conversations(db)
    finally:
        db.close()
    assert n == 1
    assert q.count("SELECT count(*) FROM coaching_sessions") == 0
    assert q.count("SELECT count(*) FROM payment_orders") == 1
    assert q.count("SELECT count(*) FROM entitlements") == 1


@pytest.mark.qa_slow
@pytest.mark.contract
def test_developer_suite_passes_on_migrated_postgres(mig_db):
    assert run_alembic(["upgrade", "head"], mig_db).returncode == 0
    env = dict(os.environ, DATABASE_URL=mig_db, DC_TEST_SCHEMA="alembic",
               PYTHONPATH=os.pathsep.join([str(APP_DIR), str(QA_DIR)]))
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests", "-m", "not e2e", "-p", "qa_no_create_all",
                        "-p", "no:cacheprovider"], cwd=str(APP_DIR), env=env, capture_output=True, text=True, timeout=900)
    tail = (r.stdout + r.stderr)[-3000:]
    q.write_metrics("public_h5_dev_suite_on_migrated_pg", {"returncode": r.returncode, "tail": tail})
    assert r.returncode == 0, "developer suite must pass on an Alembic-migrated PostgreSQL DB without create_all:\n" + tail
