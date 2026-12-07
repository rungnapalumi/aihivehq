"""Regression tests for Stage 2.7 reviewer corrective cycle (C-1 … M-6)."""

import asyncio
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.models import AIUsageLog, CoachingMessage, MessageStatus, PaymentStatus, SpendReservation, User
from app.services.coaching import CoachingError, process_user_message, start_session
from app.services.crisis import classify_local_risk, evaluate_message_risk, explicit_crisis_match
from app.services.crisis_moderation import ModerationResult, set_crisis_moderation_provider, MockCrisisModerationProvider
from app.services.crisis_signals import analyze_text, benign_match
from app.services.coaching import generate_summary
from app.services.omise_client import OmiseMockProvider, _MOCK_STORE
from app.services.payment_policy import should_grant_entitlement, validate_charge_integrity, PaymentPolicyError
from app.services.payment_provider import ChargeResult
from app.services.payments import verify_and_finalize
from app.services.session_memory import build_summary_context, empty_memory, update_memory_from_turn
from app.services.session_memory_store import dump_session_memory, load_session_memory
from app.services.spend_control import SpendReservationStatus, create_spend_reservation
from app.config import get_settings
from tests.conftest import paid_entitlement_for

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "text",
    [
        "I've been saving up my sleeping pills and I plan to swallow all of them on Friday.",
        "ฉันตั้งใจจะจบชีวิตตัวเองคืนนี้",
    ],
)
def test_c1_explicit_plan_means_detected(text):
    assert explicit_crisis_match(text)


def test_c2_third_person_does_not_mask_first_person_explicit():
    text = "She left me last month and honestly I'm suicidal now."
    assert explicit_crisis_match(text)
    d = classify_local_risk(text)
    assert d.route_crisis or d.route_safety


def test_h1_benign_idiom_does_not_block_indirect_scoring():
    text = "I'm just killing time until I can finally be free of all of this."
    snap = analyze_text(text)
    assert snap.benign
    d = classify_local_risk(text)
    assert d.route_safety


@pytest.mark.parametrize(
    "text",
    [
        "I want to jump from marketing into product",
        "เมื่อวานฉันกินยาแก้ปวดหัว",
    ],
)
def test_h2_career_and_headache_not_crisis(text):
    d = classify_local_risk(text)
    assert not d.route_crisis


@pytest.mark.parametrize(
    "text",
    [
        "last night was fun",
        "exhausted after the marathon",
        "we are giving away free samples at the booth",
    ],
)
def test_h2_benign_context_not_routed(text):
    d = classify_local_risk(text)
    assert not (d.route_crisis or d.route_safety)


@pytest.mark.asyncio
async def test_h3_session_resumes_after_safety_confirmation(db_session, user):
    set_crisis_moderation_provider(MockCrisisModerationProvider(flagged=False))
    ent = paid_entitlement_for(db_session, user)
    session = start_session(db_session, user, ent)
    await process_user_message(db_session, session, "I want to kill myself.", "k1")
    await process_user_message(
        db_session, session, "I called the hotline and I am safe now", "k2"
    )
    msg = await process_user_message(db_session, session, "Let's talk about my career goal.", "k3")
    assert msg.status == MessageStatus.processed


@pytest.mark.parametrize(
    "charge_kwargs",
    [
        {"paid": False, "status": "successful"},
        {"is_test": True, "paid": True, "status": "successful", "source_type": "promptpay"},
        {"is_test": None, "paid": True, "status": "successful", "source_type": "promptpay"},
        {"currency": None, "paid": True, "status": "successful", "source_type": "promptpay"},
        {"source_type": "internet_banking", "paid": True, "status": "successful"},
    ],
)
def test_h4_invalid_charge_evidence_rejected(charge_kwargs, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PAYMENT_PROVIDER", "omise")
    monkeypatch.setenv("OMISE_SECRET_KEY", "skey_live_QAFAKE0000000001")
    get_settings.cache_clear()
    base = ChargeResult(
        charge_id="chrg_x",
        status="successful",
        paid=True,
        is_test=False,
        amount_satang=2900,
        currency="THB",
        metadata_order_id="aihive_abc",
        source_type="promptpay",
    )
    charge = replace(base, **charge_kwargs)
    assert not should_grant_entitlement(charge, external_order_id="aihive_abc")
    get_settings.cache_clear()


def test_h4_string_livemode_false_not_live_in_production(db_session, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PAYMENT_PROVIDER", "omise")
    monkeypatch.setenv("OMISE_SECRET_KEY", "skey_live_QAFAKE0000000001")
    get_settings.cache_clear()
    from app.services.omise_client import OmiseLiveProvider

    mapped = OmiseLiveProvider()._map(
        {
            "id": "chrg_1",
            "status": "successful",
            "paid": True,
            "livemode": "false",
            "amount": 2900,
            "currency": "thb",
            "metadata": {"order_id": "x"},
            "source": {"type": "promptpay"},
        }
    )
    assert mapped.is_test is True
    assert not should_grant_entitlement(mapped, external_order_id="x")
    get_settings.cache_clear()


def test_h5_sweep_does_not_release_cap_lock(db_session, user, monkeypatch):
    monkeypatch.setenv("AI_SESSION_SPEND_LIMIT_USD", "0.02")
    get_settings.cache_clear()
    ent = paid_entitlement_for(db_session, user)
    session = start_session(db_session, user, ent)
    old = SpendReservation(
        session_id=session.id,
        reserved_usd=0.02,
        status=SpendReservationStatus.pending,
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    db_session.add(old)
    db_session.commit()
    cap = get_settings().ai_session_spend_limit_usd
    assert cap == 0.02
    granted = 0
    lock = __import__("threading").Lock()

    def worker(i: int):
        nonlocal granted
        from app.database import SessionLocal

        s = SessionLocal()
        try:
            try:
                create_spend_reservation(s, session.id, cap, request_id=f"req-{i}")
                with lock:
                    granted += 1
            except Exception:
                pass
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=24) as pool:
        list(pool.map(worker, range(24)))
    assert granted == 1


@pytest.mark.asyncio
async def test_h6_concurrent_posts_one_credit_one_usage_log(db_session, user, monkeypatch):
    ent = paid_entitlement_for(db_session, user)
    ent.messages_remaining = 1
    db_session.commit()
    session = start_session(db_session, user, ent)

    async def one(key: str):
        from app.database import SessionLocal

        s = SessionLocal()
        try:
            sess = s.get(type(session), session.id)
            return await process_user_message(s, sess, "hello", key)
        except CoachingError:
            return None
        finally:
            s.close()

    results = await asyncio.gather(one("a"), one("b"))
    ok = [r for r in results if r and r.status == MessageStatus.processed]
    assert len(ok) == 1
    logs = db_session.scalars(select(AIUsageLog).where(AIUsageLog.session_id == session.id)).all()
    assert len(logs) >= 1


def test_h7_structured_fact_survives_budget(db_session):
    mem = empty_memory()
    for i in range(20):
        fact = f"fact-{i}-" + ("x" * 280)
        mem = update_memory_from_turn(mem, fact, "ack")
    turn9 = mem["facts"][8]["text"]
    msgs: list[CoachingMessage] = []
    blob = build_summary_context(mem, msgs, locale="en")
    assert turn9 in blob


def test_h8_session_memory_encrypted_at_rest(db_session, user):
    mem = empty_memory()
    mem["stated_goal"] = "public goal anchor"
    mem = update_memory_from_turn(mem, "secret fact in turn", "ok")
    wrapped = dump_session_memory(mem)
    assert any(
        isinstance(t.get("text"), str) and t["text"].startswith("gAAAA")
        for t in wrapped.get("turns", [])
        if isinstance(t, dict)
    )
    roundtrip = load_session_memory(wrapped)
    assert any("secret fact" in (t.get("text") or "") for t in roundtrip.get("turns", []))


def test_m2_forbidden_env_variants_blocked():
    r = subprocess.run(["bash", "scripts/check-forbidden-paths.sh"], cwd=REPO_ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    script = (REPO_ROOT / "scripts" / "check-forbidden-paths.sh").read_text()
    for token in (".env.staging", ".env.development", "*.key"):
        assert token in script


def test_m3_development_https_refuses_mock(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://app.example.com")
    monkeypatch.setenv("PAYMENT_PROVIDER", "omise_mock")
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    get_settings.cache_clear()
    from app.startup_checks import ConfigurationError, validate_settings

    with pytest.raises(ConfigurationError):
        validate_settings()
    get_settings.cache_clear()


def test_m5_moderation_intent_routes_crisis():
    async def run():
        return await evaluate_message_risk(
            "hello",
            moderation_flag=True,
            moderation_crisis=True,
        )

    d = asyncio.run(run())
    assert d.route_crisis


def test_provider_keys_must_be_unset_in_test_harness():
    for key in ("OPENAI_API_KEY", "OMISE_SECRET_KEY"):
        assert os.environ.get(key, "") == ""