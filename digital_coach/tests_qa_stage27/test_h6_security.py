"""H6 — Security, configuration, secret-path guard, adapter hardening, log hygiene. Agent A public tests."""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
import textwrap
import time
import uuid
from pathlib import Path

import pytest

from tests_qa_stage27 import qa_support as q
from tests_qa_stage27.conftest import APP_DIR

pytestmark = pytest.mark.h6
REPO_ROOT = APP_DIR.parent


# --------------------------------------------------------- rate limits ------
def _issue(email, ip):
    from app.services.auth import issue_magic_link

    db = q.new_db()
    try:
        return issue_magic_link(db, email, ip=ip)
    finally:
        db.close()


def _tokens(email):
    return q.count("SELECT count(*) FROM magic_link_tokens WHERE email=:e", e=email)


def _limit(name):
    s = q.settings_obj()
    return int(getattr(s, name, s.auth_rate_limit_per_hour))


@pytest.mark.contract
def test_rate_limit_settings_exist_and_are_sane():
    s = q.settings_obj()
    for name, ceiling in (("auth_rate_limit_per_account_per_hour", 10), ("auth_rate_limit_per_ip_per_hour", 100)):
        assert q.has_setting(name), f"CONTRACT MISSING: settings.{name}"
        assert 0 < int(getattr(s, name)) <= ceiling


def test_per_account_limit_independent_of_ip():
    lim = _limit("auth_rate_limit_per_account_per_hour")
    email = "rl-account@example.test"
    for i in range(lim + 3):
        _issue(email, f"203.0.113.{i + 1}")
    assert _tokens(email) <= lim, f"one account received {_tokens(email)} links from rotating IPs (limit {lim})"


def test_per_ip_limit_independent_of_account():
    lim = _limit("auth_rate_limit_per_ip_per_hour")
    ip = "198.51.100.7"
    emails = [f"rl-ip-{i}@example.test" for i in range(lim + 3)]
    for e in emails:
        _issue(e, ip)
    total = sum(_tokens(e) for e in emails)
    assert total <= lim, f"one IP obtained {total} links across accounts (limit {lim})"


def test_limits_do_not_block_unrelated_traffic():
    lim_ip = _limit("auth_rate_limit_per_ip_per_hour")
    for i in range(lim_ip + 2):
        _issue(f"rl-noise-{i}@example.test", "198.51.100.99")
    _issue("rl-innocent@example.test", "192.0.2.10")
    assert _tokens("rl-innocent@example.test") == 1, "an unrelated account on another IP was blocked"


# --------------------------------------------------------------- CSRF -------
def _expired_token(user, monkeypatch):
    import time as _time

    from app.services.csrf import generate_csrf_token

    real = _time.time
    monkeypatch.setattr(_time, "time", lambda: real() - 3 * 3600)
    try:
        tok = generate_csrf_token(str(user.id))
    finally:
        monkeypatch.setattr(_time, "time", real)
    return tok


def _csrf_on(monkeypatch):
    monkeypatch.setattr(q.settings_obj(), "csrf_protect", True)


@pytest.mark.parametrize("kind", ["missing", "garbage", "expired", "cross_session", "anon_token_logged_in"])
@pytest.mark.parametrize("endpoint", ["start_session", "finish", "checkout", "feedback"])
def test_csrf_rejects_invalid_tokens(kind, endpoint, monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    fx = q.coaching_fixture()
    db = q.new_db()
    try:
        other = q.make_user(db)
        ent2 = q.paid_entitlement(db, fx.user)
    finally:
        db.close()
    _csrf_on(monkeypatch)
    tok = {"missing": None, "garbage": "not-a-token", "expired": _expired_token(fx.user, monkeypatch),
           "cross_session": q.csrf_for(other), "anon_token_logged_in": q.csrf_for(None)}[kind]
    data = {} if tok is None else {"csrf_token": tok}
    path, extra = {"start_session": (f"/sessions/start/{ent2.id}", {}),
                   "finish": (f"/coach/{fx.session_id}/finish", {}),
                   "checkout": ("/payments/checkout/professional", {"source_type": "promptpay"}),
                   "feedback": (f"/coach/{fx.session_id}/feedback", {"rating": "5", "benefit": "x"})}[endpoint]
    sessions_before = q.count("SELECT count(*) FROM coaching_sessions")
    orders_before = q.count("SELECT count(*) FROM payment_orders")
    r = fx.client.post(path, data={**extra, **data}, follow_redirects=False)
    assert r.status_code == 403, f"{endpoint} accepted a {kind} CSRF token ({r.status_code})"
    assert q.count("SELECT count(*) FROM coaching_sessions") == sessions_before
    assert q.count("SELECT count(*) FROM payment_orders") == orders_before


@pytest.mark.regression_guard
def test_csrf_accepts_valid_token(monkeypatch):
    fx = q.coaching_fixture()
    _csrf_on(monkeypatch)
    r = fx.client.post(f"/coach/{fx.session_id}/finish", data={"csrf_token": q.csrf_for(fx.user)}, follow_redirects=False)
    assert r.status_code in (302, 303)


# ------------------------------------------------- summary via POST only ----
def _summaries():
    return q.count("SELECT count(*) FROM ai_usage_logs WHERE call_type='summary'") + \
        q.count("SELECT count(*) FROM coaching_sessions WHERE summary_json IS NOT NULL")


def test_get_summary_page_does_not_generate(monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    fx = q.coaching_fixture()
    q.post_message(fx.client, fx.session_id, "Let's plan my week.")
    fx.client.get(f"/coach/{fx.session_id}/summary")
    assert len(spy.summary_calls) == 0 and _summaries() == 0, "GET /coach/{id}/summary triggered AI summary generation"


@pytest.mark.contract
def test_post_summary_requires_csrf_and_ownership(monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    fx = q.coaching_fixture()
    q.post_message(fx.client, fx.session_id, "Let's plan my week.")
    db = q.new_db()
    try:
        intruder = q.make_user(db)
    finally:
        db.close()
    _csrf_on(monkeypatch)
    ic = q.client_for(intruder)
    r1 = ic.post(f"/coach/{fx.session_id}/summary", data={"csrf_token": q.csrf_for(intruder)}, follow_redirects=False)
    assert r1.status_code in (403, 404), f"non-owner POST summary returned {r1.status_code}"
    r2 = fx.client.post(f"/coach/{fx.session_id}/summary", data={}, follow_redirects=False)
    assert r2.status_code == 403, f"POST summary without CSRF returned {r2.status_code}"
    r3 = q.client_for(None).post(f"/coach/{fx.session_id}/summary", data={"csrf_token": q.csrf_for(None)},
                                 follow_redirects=False)
    assert r3.status_code in (401, 403, 404)
    assert len(spy.summary_calls) == 0 and _summaries() == 0
    r4 = fx.client.post(f"/coach/{fx.session_id}/summary", data={"csrf_token": q.csrf_for(fx.user)},
                        follow_redirects=False)
    assert r4.status_code in (200, 302, 303), f"owner POST summary failed ({r4.status_code})"
    assert len(spy.summary_calls) == 1


# -------------------------------------------- explicit APP_ENV / startup ----
_STARTUP = textwrap.dedent("""
    import sys
    try:
        from fastapi.testclient import TestClient
        from app.main import app
        with TestClient(app) as c:
            c.get("/health")
        print("STARTED")
    except BaseException as e:
        print("REFUSED", type(e).__name__)
        sys.exit(3)
""")


def _startup(env_over: dict, drop: tuple = ()):
    env = {k: v for k, v in os.environ.items() if k not in drop and not k.startswith("PYTEST")}
    env.update(env_over)
    env["PYTHONPATH"] = str(APP_DIR)
    r = subprocess.run([sys.executable, "-c", _STARTUP], cwd=str(APP_DIR), env=env, capture_output=True, text=True,
                       timeout=120)
    return r.returncode == 0 and "STARTED" in r.stdout, r


SECURE_FAKES = {"AI_PROVIDER": "openai", "OPENAI_API_KEY": "qa-fake-openai-key-not-real", "PAYMENT_PROVIDER": "omise",
                "EMAIL_SENDER": "smtp", "ADMIN_EMAILS": "ops@example.test", "ALLOW_DEV_PAYMENT_SIMULATION": "false"}


@pytest.mark.parametrize("case", ["missing", "empty", "prod", "Production", "stage", "preview", "local"])
def test_app_refuses_to_start_without_valid_explicit_app_env(case):
    if case == "missing":
        ok, r = _startup({}, drop=("APP_ENV",))
    else:
        ok, r = _startup({"APP_ENV": "" if case == "empty" else case})
    assert not ok, f"application started with APP_ENV={case!r}: {r.stdout[-300:]}"


@pytest.mark.parametrize("over", [
    {"APP_ENV": "staging", "PAYMENT_PROVIDER": "omise_mock"},
    {"APP_ENV": "production", "ALLOW_DEV_PAYMENT_SIMULATION": "true"},
    {"APP_ENV": "staging", "AI_PROVIDER": "mock"},
], ids=["staging-mock-payments", "production-simulation", "staging-mock-ai"])
def test_external_environments_refuse_mock_or_simulation(over):
    env = dict(SECURE_FAKES, OMISE_SECRET_KEY=q.FAKE_LIVE_KEY if over["APP_ENV"] == "production" else q.FAKE_TEST_KEY)
    env.update(over)
    ok, r = _startup(env)
    assert not ok, f"externally accessible env started with {over}"


@pytest.mark.regression_guard
def test_test_env_starts():
    ok, r = _startup({"APP_ENV": "test"})
    assert ok, r.stdout[-500:] + r.stderr[-1500:]


# --------------------------------------------- forbidden-path guard ---------
GUARD = REPO_ROOT / "scripts" / "check-forbidden-paths.sh"
MUST_FAIL = [".env", "apps/web/.env", "digital_coach/.env.local", "deep/a/b/.env.production", "config/credentials.json",
             "x/y/secrets.json", "data/app.db", "nested/dir/store.sqlite", "nested/dir/store.sqlite3",
             "keys/server.pem", "ops/.ssh/id_rsa", "ops/id_ed25519", "certs/client.p12", "certs/client.pfx"]
MUST_PASS = [".env.example", "digital_coach/.env.example", "apps/web/.env.sample", "apps/web/.env.template",
             "README.md", "src/environment.py", "docs/env-setup.md"]


def _guard_repo(tmp_path, files):
    if shutil.which("git") is None:
        pytest.skip("git not available")
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copy(GUARD, root / "scripts" / "check-forbidden-paths.sh")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    for f in files:
        p = root / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("synthetic placeholder, not a secret\n")
    subprocess.run(["git", "add", "-f", "-A"], cwd=root, check=True)
    return subprocess.run(["bash", "scripts/check-forbidden-paths.sh"], cwd=root, capture_output=True, text=True)


@pytest.mark.parametrize("path", MUST_FAIL)
def test_guard_blocks_nested_credential_and_env_files(path, tmp_path):
    r = _guard_repo(tmp_path, [path, "README.md"])
    assert r.returncode != 0, f"forbidden-path guard did not block {path}"


@pytest.mark.parametrize("path", MUST_PASS)
def test_guard_allows_templates_and_normal_files(path, tmp_path):
    r = _guard_repo(tmp_path, [path])
    assert r.returncode == 0, f"guard wrongly blocked {path}: {r.stdout[-300:]}"


# -------------------------------------------- bounded OpenAI retries --------
def test_openai_attempts_are_bounded(monkeypatch):
    import httpx
    import openai

    calls = []

    async def handler(req):
        calls.append(time.monotonic())
        return httpx.Response(500, json={"error": {"message": "qa synthetic server error"}})

    Orig = openai.AsyncOpenAI

    class QAOpenAI(Orig):
        def __init__(self, *a, **kw):
            kw["http_client"] = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            kw["base_url"] = "https://api.openai.invalid/v1"
            super().__init__(*a, **kw)

    monkeypatch.setattr(openai, "AsyncOpenAI", QAOpenAI)
    monkeypatch.setattr(q.settings_obj(), "openai_api_key", "qa-fake-openai-key-not-real")
    from app.services.ai_provider import AIProviderError, OpenAIProvider

    p = OpenAIProvider()
    t0 = time.monotonic()
    with pytest.raises(AIProviderError):
        asyncio.run(p.coach_reply("system", "hello", []))
    assert len(calls) <= 3, f"{len(calls)} HTTP attempts for one coaching reply (bound: 3 total)"
    assert time.monotonic() - t0 < 60
    calls.clear()
    with pytest.raises(AIProviderError):
        asyncio.run(p.coaching_summary("system", ["ctx"], ""))
    assert len(calls) <= 3, f"{len(calls)} HTTP attempts for one summary (bound: 3 total)"


# ------------------------------------------------------- log hygiene --------
def test_auth_logs_do_not_contain_email_or_token(caplog):
    caplog.set_level(logging.DEBUG)
    email = "log-hygiene-probe@example.test"
    _issue(email, "192.0.2.44")
    fmt = logging.Formatter("%(name)s %(message)s")
    blob = "\n".join(fmt.format(r) for r in caplog.records)
    assert email not in blob, "full email address written to application logs"
    assert "token=" not in blob, "magic-link token written to application logs"
