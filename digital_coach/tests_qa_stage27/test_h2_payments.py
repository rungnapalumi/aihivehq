"""H2 — Payment integrity (commercial blocker). Agent A public acceptance tests.

All provider traffic goes to an in-process FakeOmise via httpx.MockTransport; the network guard
blocks everything else. Keys are synthetic strings ("skey_test_QAFAKE…", "skey_live_QAFAKE…").
No live transaction or external API call is made.
"""
from __future__ import annotations

import uuid

import pytest

from tests_qa_stage27 import qa_support as q
from tests_qa_stage27.qa_support import _MISSING

pytestmark = pytest.mark.h2
M = _MISSING


def _new_user():
    db = q.new_db()
    try:
        return q.make_user(db)
    finally:
        db.close()


def purchase(monkeypatch, env, provider, settle=None):
    fake = q.install_fake_omise(monkeypatch)
    q.configure_env(monkeypatch, env, provider)
    u = _new_user()
    c = q.client_for(u)
    code, oid = q.checkout_http(c, u)
    out = {"checkout": code, "order": oid, "finalize": None, "client": c, "user": u}
    if oid is None:
        return fake, out
    if provider == "mock":
        r = c.post(f"/payments/promptpay/{oid}/simulate", data={"csrf_token": q.csrf_for(u)}, follow_redirects=False)
    else:
        cid = q.charge_id_of(oid)
        if cid:
            fake.settle(cid, **(settle or {}))
        r = c.get(f"/payments/status/{oid}")
    out["finalize"] = r.status_code
    return fake, out


MATRIX = []
for env in ("development", "test"):
    MATRIX += [(env, "mock", None, True), (env, "testkey", False, True), (env, "testkey", True, False),
               (env, "testkey", M, False), (env, "livekey", True, False)]
MATRIX += [("staging", "testkey", False, True), ("staging", "testkey", True, False), ("staging", "testkey", M, False),
           ("staging", "livekey", True, False), ("staging", "livekey", False, False), ("staging", "mock", None, False)]
MATRIX += [("production", "livekey", True, True), ("production", "livekey", False, False),
           ("production", "livekey", M, False), ("production", "testkey", False, False),
           ("production", "testkey", True, False), ("production", "mock", None, False)]


def _mid(p):
    env, prov, lm, exp = p
    lm_s = "na" if lm is None else ("missing" if lm is M else ("live" if lm else "test"))
    return f"{env}-{prov}-charge_{lm_s}-{'GRANT' if exp else 'DENY'}"


@pytest.mark.parametrize("env,provider,livemode,expect_grant", MATRIX, ids=[_mid(p) for p in MATRIX])
def test_payment_environment_matrix(env, provider, livemode, expect_grant, monkeypatch):
    settle = {} if livemode is None else {"livemode": livemode}
    fake, out = purchase(monkeypatch, env, provider, settle)
    n = q.entitlements_for(out["user"].id)
    if expect_grant:
        assert n == 1, f"valid {env}/{provider} payment must grant exactly one entitlement (got {n}; {out})"
        msgs = q.count("SELECT messages_total FROM entitlements WHERE user_id=:u", u=out["user"].id)
        assert msgs == 20
    else:
        assert n == 0, f"{env}/{provider}/livemode={livemode!r} must NOT grant an entitlement"
    assert (out["finalize"] or 200) < 500 and out["checkout"] < 500 or out["checkout"] == 503, out
    if env != "production":
        assert not any(k == "live" for _, _, k in fake.requests), "a live key was used outside production"
    if env == "production":
        assert not any(k == "test" for _, _, k in fake.requests), "a test key was used in production"
    if env == "staging":
        assert not any(k == "live" for _, _, k in fake.requests)


CORRECT = {"development": ("testkey", False), "test": ("testkey", False), "staging": ("testkey", False),
           "production": ("livekey", True)}
BAD = {
    "missing_order_ref": {"metadata": {}},
    "mismatched_order_ref": {"metadata": {"order_id": "aihive_000000000000000000000000"}},
    "amount_2800": {"amount": 2800},
    "amount_29": {"amount": 29},
    "currency_usd": {"currency": "usd"},
    "status_failed": {"status": "failed", "paid": False},
    "status_expired": {"status": "expired", "paid": False},
    "status_cancelled": {"status": "cancelled", "paid": False},
    "status_pending": {"status": "pending", "paid": False},
    "method_card": {"source_type": "card"},
    "paid_but_status_failed": {"status": "failed", "paid": True},
}
INTEGRITY = [(e, k) for e in CORRECT for k in BAD]


@pytest.mark.parametrize("env,case", INTEGRITY, ids=[f"{e}-{k}" for e, k in INTEGRITY])
def test_invalid_charge_never_grants(env, case, monkeypatch):
    prov, lm = CORRECT[env]
    settle = dict(BAD[case], livemode=lm)
    fake, out = purchase(monkeypatch, env, prov, settle)
    assert out["order"] is not None, f"correct {env} configuration must allow checkout ({out['checkout']})"
    assert q.entitlements_for(out["user"].id) == 0, f"{env}/{case} granted an entitlement"
    assert (out["finalize"] or 200) < 500, f"{env}/{case} caused a server error"
    if case in ("status_failed", "status_expired", "status_cancelled"):
        st = q.count("SELECT count(*) FROM payment_orders WHERE id=:i AND status::text=:s",
                     i=out["order"], s=case.split("_")[1])
        assert st == 1, "terminal provider status must be recorded on the order"


@pytest.mark.parametrize("env,key,should_pass", [
    ("production", "live", True), ("production", "test", False), ("staging", "test", True),
    ("staging", "live", False), ("development", "live", False), ("test", "live", False)],
    ids=["prod-live-ok", "prod-test-refused", "staging-test-ok", "staging-live-refused", "dev-live-refused",
         "test-live-refused"])
def test_credential_type_must_match_environment(env, key, should_pass, monkeypatch):
    from app.startup_checks import ConfigurationError, validate_settings

    s = q.settings_obj()
    for name, val in {"app_env": env, "payment_provider": "omise",
                      "omise_secret_key": q.FAKE_LIVE_KEY if key == "live" else q.FAKE_TEST_KEY,
                      "ai_provider": "openai", "openai_api_key": "qa-fake-openai-key-not-real",
                      "email_sender": "smtp", "admin_emails": "ops@example.test",
                      "allow_dev_payment_simulation": False}.items():
        monkeypatch.setattr(s, name, val)
    if should_pass:
        validate_settings()
    else:
        with pytest.raises(ConfigurationError):
            validate_settings()


# ---------------------------------------------------------- ownership -------
def test_unauthorized_order_access_is_denied(monkeypatch):
    q.install_fake_omise(monkeypatch)
    q.configure_env(monkeypatch, "test", "mock")
    a, b = _new_user(), _new_user()
    ca, cb = q.client_for(a), q.client_for(b)
    code, oid = q.checkout_http(ca, a)
    assert oid is not None
    r1 = cb.get(f"/payments/status/{oid}")
    r2 = cb.post(f"/payments/promptpay/{oid}/simulate", data={"csrf_token": q.csrf_for(b)}, follow_redirects=False)
    r3 = cb.get(f"/payments/confirmation/{oid}")
    r4 = cb.get(f"/payments/promptpay/{oid}")
    for r in (r1, r2, r3, r4):
        assert r.status_code in (403, 404), f"cross-user order access returned {r.status_code}"
    assert q.entitlements_for(b.id) == 0 and q.entitlements_for(a.id) == 0
    ca.post(f"/payments/promptpay/{oid}/simulate", data={"csrf_token": q.csrf_for(a)}, follow_redirects=False)
    assert q.entitlements_for(a.id) == 1 and q.entitlements_for(b.id) == 0


# ------------------------------------------------- duplicates / idempotency --
def _paid_test_order(monkeypatch):
    fake = q.install_fake_omise(monkeypatch)
    q.configure_env(monkeypatch, "test", "testkey")
    u = _new_user()
    c = q.client_for(u)
    _, oid = q.checkout_http(c, u)
    cid = q.charge_id_of(oid)
    fake.settle(cid, livemode=False)
    return fake, u, c, oid, cid


def _webhook(client, event_id, cid):
    return client.post("/webhooks/omise", json={"object": "event", "id": event_id, "key": "charge.complete",
                                                "data": {"object": "charge", "id": cid}})


def test_duplicate_callbacks_grant_once(monkeypatch):
    fake, u, c, oid, cid = _paid_test_order(monkeypatch)
    anon = q.client_for(None)
    rs = [_webhook(anon, "evnt_qa_1", cid), _webhook(anon, "evnt_qa_1", cid), _webhook(anon, "evnt_qa_2", cid),
          c.get(f"/payments/status/{oid}"), c.get(f"/payments/status/{oid}")]
    assert all(r.status_code < 500 for r in rs), [r.status_code for r in rs]
    assert q.entitlements_for(u.id) == 1
    assert q.count("SELECT messages_total FROM entitlements WHERE user_id=:u", u=u.id) == 20


@pytest.mark.parametrize("pattern", ["distinct_events", "same_event", "mixed_with_status_polls"])
def test_concurrent_duplicate_payment_events(pattern, monkeypatch):
    fake, u, c, oid, cid = _paid_test_order(monkeypatch)
    from app.services.auth import sign_session

    def fire(i):
        cl = q.client_for(None)
        if pattern == "distinct_events":
            return _webhook(cl, f"evnt_qa_c{i}", cid).status_code
        if pattern == "same_event":
            return _webhook(cl, "evnt_qa_same", cid).status_code
        if i % 2:
            cl.cookies.set("dc_session", sign_session(str(u.id)))
            return cl.get(f"/payments/status/{oid}").status_code
        return _webhook(cl, f"evnt_qa_m{i}", cid).status_code

    res = q.run_concurrently(20, fire)
    errs = [r for r in res if r[0] == "err" or (r[0] == "ok" and r[1] >= 500)]
    assert q.entitlements_for(u.id) == 1, "concurrent payment events must grant exactly one entitlement"
    assert not errs, f"concurrent duplicate events caused errors/5xx: {errs[:3]}"


@pytest.mark.regression_guard
def test_webhook_payload_is_not_trusted(monkeypatch):
    fake = q.install_fake_omise(monkeypatch)
    q.configure_env(monkeypatch, "test", "testkey")
    u = _new_user()
    c = q.client_for(u)
    _, oid = q.checkout_http(c, u)
    cid = q.charge_id_of(oid)  # provider still reports "pending"
    r = q.client_for(None).post("/webhooks/omise", json={
        "id": "evnt_qa_forged", "key": "charge.complete",
        "data": {"id": cid, "status": "successful", "paid": True, "livemode": False, "amount": 2900,
                 "currency": "thb", "metadata": {"order_id": "x"}}})
    assert r.status_code < 500
    assert q.entitlements_for(u.id) == 0


@pytest.mark.regression_guard
def test_webhook_for_unknown_charge_is_harmless(monkeypatch):
    q.install_fake_omise(monkeypatch)
    q.configure_env(monkeypatch, "test", "testkey")
    r = _webhook(q.client_for(None), "evnt_qa_unknown", "chrg_test_doesnotexist")
    assert r.status_code < 500
    assert q.count("SELECT count(*) FROM entitlements") == 0


@pytest.mark.regression_guard
def test_price_is_thb29_promptpay_only(monkeypatch):
    fake = q.install_fake_omise(monkeypatch)
    q.configure_env(monkeypatch, "test", "testkey")
    u = _new_user()
    c = q.client_for(u)
    _, oid = q.checkout_http(c, u)
    posts = [x for x in fake.requests if x[0] == "POST"]
    assert posts, "no charge created"
    ch = list(fake.charges.values())[0]
    assert ch["amount"] == 2900 and ch["currency"] == "thb" and ch["source"]["type"] == "promptpay"
    r = c.post("/payments/checkout/professional", data={"source_type": "card", "csrf_token": q.csrf_for(u)},
               follow_redirects=False)
    assert r.status_code >= 400 and r.status_code < 500 or r.status_code == 503
