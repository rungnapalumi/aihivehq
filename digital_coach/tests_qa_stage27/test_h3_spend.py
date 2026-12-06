"""H3 — Atomic financial control. Agent A public acceptance tests (PostgreSQL, independent connections).

Approved limits (future integration limits; no spend authorised in Stage 2.7):
USD 0.10/session, USD 1/day, USD 10/month, USD 10 cumulative.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from tests_qa_stage27 import qa_support as q

pytestmark = pytest.mark.h3
N = 24  # >= 20 simultaneous requests


def _spend():
    from app.services import spend_control as sc

    return sc


def _sessions(n_users: int, per_user: int = 1):
    """Create n_users users, each with a paid entitlement and `per_user` coaching sessions. Returns session ids."""
    from app.services.coaching import start_session

    out = []
    db = q.new_db()
    try:
        for _ in range(n_users):
            u = q.make_user(db)
            ent = q.paid_entitlement(db, u)
            for _ in range(per_user):
                out.append(start_session(db, u, ent).id)
    finally:
        db.close()
    return out


def _seed_usage(session_id, usd: float):
    from app.models import AIUsageLog

    db = q.new_db()
    try:
        db.add(AIUsageLog(session_id=session_id, call_type="coach_reply", model="qa-seed", prompt_tokens=0,
                          completion_tokens=0, estimated_cost_usd=usd))
        db.commit()
    finally:
        db.close()


def _set_cumulative(usd: float):
    with q.engine().begin() as c:
        c.execute(text("UPDATE spend_budgets SET cumulative_spend_usd=:v WHERE id=1"), {"v": usd})


def _race(session_ids, amount=0.02, n=N, request_ids=None):
    sc = _spend()

    def attempt(i):
        db = q.new_db()
        try:
            kw = {}
            if request_ids is not None:
                kw["request_id"] = request_ids[i]
            return sc.create_spend_reservation(db, session_ids[i % len(session_ids)], amount, **kw)
        finally:
            db.close()

    res = q.run_concurrently(n, attempt)
    ok = [r[1] for r in res if r[0] == "ok"]
    limited = [r[1] for r in res if r[0] == "err" and isinstance(r[1], sc.SpendLimitExceeded)]
    errors = [r[1] for r in res if r[0] == "err" and not isinstance(r[1], sc.SpendLimitExceeded)]
    return ok, limited, errors


def _pending_total() -> float:
    with q.engine().connect() as c:
        return float(c.execute(text("SELECT coalesce(sum(reserved_usd),0) FROM spend_reservations "
                                    "WHERE status::text='pending'")).scalar())


def _assert_exactly_one(ok, limited, errors, label):
    q.write_metrics(f"public_h3_{label}", {"granted": len(ok), "limited": len(limited), "errors": [repr(e) for e in errors]})
    assert not errors, f"{label}: unexpected errors under concurrency: {errors[:3]!r}"
    assert len(ok) == 1, f"{label}: capacity for ONE reservation but {len(ok)} concurrent requests were granted"


# ----------------------------------------------------- the original race -----
def test_original_six_request_race_cumulative(monkeypatch):
    sids = _sessions(6)
    _set_cumulative(9.97)
    ok, lim, err = _race(sids, 0.02, n=6)
    _assert_exactly_one(ok, lim, err, "six_request_cumulative")


# ------------------------------------------------- all four caps, N >= 20 ----
def test_session_cap_concurrent_same_session(monkeypatch):
    sid = _sessions(1)[0]
    with q.engine().begin() as c:
        c.execute(text("UPDATE coaching_sessions SET session_spend_usd=0.07 WHERE id=:i"), {"i": sid})
    ok, lim, err = _race([sid], 0.02)
    _assert_exactly_one(ok, lim, err, "session_cap")


def test_daily_cap_concurrent_multi_user(monkeypatch):
    sids = _sessions(N)
    _seed_usage(sids[0], 0.97)
    ok, lim, err = _race(sids, 0.02)
    _assert_exactly_one(ok, lim, err, "daily_cap")


def test_monthly_cap_concurrent_multi_user(monkeypatch):
    q.set_setting(monkeypatch, "ai_daily_spend_limit_usd", 1000.0)
    sids = _sessions(N)
    _seed_usage(sids[0], 9.97)
    ok, lim, err = _race(sids, 0.02)
    _assert_exactly_one(ok, lim, err, "monthly_cap")


def test_cumulative_cap_concurrent_multi_user(monkeypatch):
    q.set_setting(monkeypatch, "ai_daily_spend_limit_usd", 1000.0)
    q.set_setting(monkeypatch, "ai_monthly_spend_limit_usd", 1000.0)
    sids = _sessions(N)
    _set_cumulative(9.97)
    ok, lim, err = _race(sids, 0.02)
    _assert_exactly_one(ok, lim, err, "cumulative_cap")


def test_caps_hold_with_capacity_for_several(monkeypatch):
    """Room for exactly 3 reservations: never more than 3 granted and never more than the remaining budget pending."""
    sids = _sessions(N)
    _seed_usage(sids[0], 0.93)  # daily remaining 0.07 -> three reservations of 0.02
    ok, lim, err = _race(sids, 0.02)
    assert not err, err[:3]
    assert len(ok) == 3, f"expected exactly 3 grants, got {len(ok)}"
    assert _pending_total() <= 0.07 + 1e-9


# ------------------------------------------------- end-to-end message flow ---
def _send_parallel(fixtures, spy_delay=0.3):
    from app.services.coaching import CoachingError, get_session_for_user, process_user_message

    def go(i):
        fx = fixtures[i % len(fixtures)]
        db = q.new_db()
        try:
            s = get_session_for_user(db, fx[1], fx[0])
            try:
                m = asyncio.run(process_user_message(db, s, "Let's work on my weekly plan.", uuid.uuid4().hex))
                return m.status.value if hasattr(m.status, "value") else str(m.status)
            except CoachingError as e:
                return f"limited:{e}"
        finally:
            db.close()

    return q.run_concurrently(len(fixtures), go)


def test_no_ai_call_without_valid_reservation_and_caps_hold_end_to_end(monkeypatch):
    spy = q.make_spy_ai(delay=0.3, reservation_probe=True)
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    db = q.new_db()
    from app.services.coaching import start_session

    fixtures = []
    try:
        for _ in range(N):
            u = q.make_user(db)
            ent = q.paid_entitlement(db, u)
            fixtures.append((u.id, start_session(db, u, ent).id, ent.id))
    finally:
        db.close()
    q.set_setting(monkeypatch, "ai_daily_spend_limit_usd", 1000.0)
    q.set_setting(monkeypatch, "ai_monthly_spend_limit_usd", 1000.0)
    _set_cumulative(9.97)  # room for exactly one 0.02 reservation
    res = _send_parallel(fixtures)
    processed = [r for r in res if r[0] == "ok" and r[1] == "processed"]
    errors = [r for r in res if r[0] == "err"]
    assert not errors, f"unhandled errors: {errors[:3]!r}"
    assert len(spy.coach_calls) <= 1, f"{len(spy.coach_calls)} AI calls started with capacity for one"
    assert len(processed) <= 1
    assert all(n >= 1 for n in spy.reservation_seen), "an AI call started without a pending reservation"
    used = sum(20 - q.messages_remaining(f[2]) for f in fixtures)
    assert used == len(processed), "credits consumed must equal processed messages"


def test_duplicate_idempotency_key_concurrent_single_consumption(monkeypatch):
    from app.services.coaching import CoachingError, get_session_for_user, process_user_message

    spy = q.make_spy_ai(delay=0.3)
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    fx = q.coaching_fixture()
    key = "qa-dup-key-1"

    def go(i):
        db = q.new_db()
        try:
            s = get_session_for_user(db, fx.session_id, fx.user.id)
            try:
                return asyncio.run(process_user_message(db, s, "Help me prepare for Monday.", key)).status
            except CoachingError as e:
                return f"limited:{e}"
        finally:
            db.close()

    res = q.run_concurrently(10, go)
    errors = [r for r in res if r[0] == "err"]
    assert q.messages_remaining(fx.ent.id) == 19, "duplicate request must consume exactly one credit"
    assert len(spy.coach_calls) == 1, f"duplicate request made {len(spy.coach_calls)} AI calls"
    assert not errors, f"duplicate concurrent requests raised: {errors[:3]!r}"


@pytest.mark.contract
def test_duplicate_reservation_request_id_is_idempotent(monkeypatch):
    sc = _spend()
    sid = _sessions(1)[0]
    db = q.new_db()
    try:
        try:
            a = sc.create_spend_reservation(db, sid, 0.02, request_id="qa-req-1")
        except TypeError:
            pytest.fail("CONTRACT MISSING: create_spend_reservation(db, session_id, usd, request_id=...)")
        b = sc.create_spend_reservation(db, sid, 0.02, request_id="qa-req-1")
    finally:
        db.close()
    assert a == b
    assert abs(_pending_total() - 0.02) < 1e-9
    ok, lim, err = _race([sid], 0.02, n=N, request_ids=["qa-req-2"] * N)
    assert not err and len(set(map(str, ok))) == 1 and len(ok) == N
    assert abs(_pending_total() - 0.04) < 1e-9, "duplicate request ids must not create extra reservations"


# --------------------------------------- uncertainty, expiry, interruption ---
def _unreconciled(db):
    sc = _spend()
    f = getattr(sc, "list_unreconciled_reservations", None)
    if f is None:
        pytest.fail("CONTRACT MISSING: spend_control.list_unreconciled_reservations(db)")
    return list(f(db))


def test_expired_reservation_is_conservative_and_auditable(monkeypatch):
    sc = _spend()
    q.set_setting(monkeypatch, "ai_daily_spend_limit_usd", 1000.0)
    q.set_setting(monkeypatch, "ai_monthly_spend_limit_usd", 1000.0)
    sids = _sessions(2)
    _set_cumulative(9.97)
    db = q.new_db()
    try:
        rid = sc.create_spend_reservation(db, sids[0], 0.02)
    finally:
        db.close()
    # simulate a crashed worker: reservation never committed/released, now past its TTL
    with q.engine().begin() as c:
        c.execute(text("UPDATE spend_reservations SET expires_at=now() - interval '1 hour' WHERE id=:i"), {"i": rid})
    db = q.new_db()
    try:
        sc.sweep_expired_reservations(db)
        with pytest.raises(sc.SpendLimitExceeded):
            sc.create_spend_reservation(db, sids[1], 0.02)
        ids = {str(getattr(r, "id", r)) for r in _unreconciled(db)}
        assert str(rid) in ids, "expired, unreconciled reservation must be visible for reconciliation"
    finally:
        db.close()


@pytest.mark.contract
def test_reconcile_records_actual_cost_and_clears_audit_list(monkeypatch):
    sc = _spend()
    sid = _sessions(1)[0]
    db = q.new_db()
    try:
        rid = sc.create_spend_reservation(db, sid, 0.02)
    finally:
        db.close()
    with q.engine().begin() as c:
        c.execute(text("UPDATE spend_reservations SET expires_at=now() - interval '1 hour' WHERE id=:i"), {"i": rid})
    db = q.new_db()
    try:
        sc.sweep_expired_reservations(db)
        assert str(rid) in {str(getattr(r, "id", r)) for r in _unreconciled(db)}
        rec = getattr(sc, "reconcile_reservation", None)
        if rec is None:
            pytest.fail("CONTRACT MISSING: spend_control.reconcile_reservation(db, reservation_id, actual_usd)")
        rec(db, rid, 0.0123)
        assert str(rid) not in {str(getattr(r, "id", r)) for r in _unreconciled(db)}
    finally:
        db.close()
    cum = q.count("SELECT round(cumulative_spend_usd::numeric * 10000) FROM spend_budgets WHERE id=1")
    assert cum == 123, "reconciled actual cost must be recorded in cumulative spend"


@pytest.mark.contract
def test_uncertain_provider_outcome_keeps_reservation(monkeypatch):
    from app.services import ai_provider as ap

    Timeout = getattr(ap, "AIProviderTimeout", None)
    if Timeout is None:
        pytest.fail("CONTRACT MISSING: app.services.ai_provider.AIProviderTimeout(AIProviderError)")
    spy = q.make_spy_ai(fail_calls={0: Timeout("timed out after request was sent")})
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    q.set_setting(monkeypatch, "ai_daily_spend_limit_usd", 1000.0)
    q.set_setting(monkeypatch, "ai_monthly_spend_limit_usd", 1000.0)
    fx = q.coaching_fixture()
    _set_cumulative(9.97)
    code, body = q.post_message(fx.client, fx.session_id, "Help me plan my week.")
    assert q.route_of(code, body) != "coaching" and code < 500
    assert q.messages_remaining(fx.ent.id) == 20, "uncertain outcome must not consume a credit"
    code2, body2 = q.post_message(fx.client, fx.session_id, "Help me plan my week (retry).")
    assert q.route_of(code2, body2) != "coaching", "uncertain spend was released; cap could be exceeded"
    assert len(spy.coach_calls) == 1
    db = q.new_db()
    try:
        assert len(_unreconciled(db)) >= 1
    finally:
        db.close()


def test_process_interruption_mid_call(monkeypatch):
    sc = _spend()
    spy = q.make_spy_ai(fail_calls={0: asyncio.CancelledError()})
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    q.set_setting(monkeypatch, "ai_daily_spend_limit_usd", 1000.0)
    q.set_setting(monkeypatch, "ai_monthly_spend_limit_usd", 1000.0)
    from app.services.coaching import get_session_for_user, process_user_message

    fx = q.coaching_fixture()
    _set_cumulative(9.97)
    db = q.new_db()
    try:
        s = get_session_for_user(db, fx.session_id, fx.user.id)
        with pytest.raises(BaseException):
            asyncio.run(process_user_message(db, s, "Plan my quarter.", "qa-int-1"))
    finally:
        db.close()
    assert q.messages_remaining(fx.ent.id) == 20
    with q.engine().begin() as c:
        c.execute(text("UPDATE spend_reservations SET expires_at=now() - interval '1 hour'"))
    db = q.new_db()
    try:
        sc.sweep_expired_reservations(db)
        with pytest.raises(sc.SpendLimitExceeded):
            sc.create_spend_reservation(db, fx.session_id, 0.02)
        assert len(_unreconciled(db)) >= 1, "interrupted reservation must be auditable"
    finally:
        db.close()


@pytest.mark.regression_guard
def test_rejected_reservation_makes_no_ai_call(monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    fx = q.coaching_fixture()
    _set_cumulative(10.0)
    code, body = q.post_message(fx.client, fx.session_id, "Help me plan my week.")
    assert q.route_of(code, body) != "coaching"
    assert len(spy.coach_calls) == 0 and q.messages_remaining(fx.ent.id) == 20


# --------------------------------------------- capacity for paid sessions ---
def test_paid_unstarted_entitlements_reserve_capacity(monkeypatch):
    q.install_fake_omise(monkeypatch)
    q.configure_env(monkeypatch, "test", "mock")
    db = q.new_db()
    try:
        a = q.make_user(db)
        q.paid_entitlement(db, a)           # paid, session not yet started (needs up to USD 0.10)
        b = q.make_user(db)
    finally:
        db.close()
    _set_cumulative(9.85)                    # 9.85 + 0.10 (A) + 0.10 (new) > 10.00
    code, oid = q.checkout_http(q.client_for(b), b)
    assert oid is None, "new purchase accepted although completion capacity for existing paid entitlements is not assured"


@pytest.mark.regression_guard
def test_existing_paid_session_can_complete_when_sales_closed(monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    fx = q.coaching_fixture()
    _set_cumulative(9.88)
    for i in range(3):
        code, body = q.post_message(fx.client, fx.session_id, f"Step {i}: let's continue my plan.")
        assert q.route_of(code, body) == "coaching", (code, body)


def test_concurrent_checkouts_cannot_oversell_capacity(monkeypatch):
    q.install_fake_omise(monkeypatch)
    q.configure_env(monkeypatch, "test", "mock")
    db = q.new_db()
    try:
        users = [q.make_user(db) for _ in range(N)]
    finally:
        db.close()
    _set_cumulative(9.85)  # capacity for exactly one more USD 0.10 session

    def go(i):
        return q.checkout_http(q.client_for(users[i]), users[i])

    res = q.run_concurrently(N, go)
    created = [r for r in res if r[0] == "ok" and r[1][1] is not None]
    errs = [r for r in res if r[0] == "err" or (r[0] == "ok" and r[1][0] >= 500 and r[1][0] != 503)]
    assert not errs, errs[:3]
    assert len(created) <= 1, f"{len(created)} concurrent checkouts accepted with capacity for one"


@pytest.mark.regression_guard
def test_approved_limits_preserved():
    s = q.settings_obj()
    assert s.ai_session_spend_limit_usd == 0.10
    assert s.ai_daily_spend_limit_usd == 1.00
    assert s.ai_monthly_spend_limit_usd == 10.00
    assert s.ai_cumulative_cap_usd == 10.00
    assert s.product_price_satang == 2900 and s.product_messages == 20
    assert s.ai_max_reply_tokens <= 450 and s.ai_max_summary_tokens <= 900
