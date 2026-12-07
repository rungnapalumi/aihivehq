"""Helpers for the Stage 2.7 QA suites (public + hidden). Agent A. DO NOT EDIT OR WEAKEN.

Interface contracts relied on here are listed in ACCEPTANCE_CRITERIA.md §2 (C-1 … C-14).
Where a contract is missing on the baseline, a clearly-labelled fallback is used so the
baseline run demonstrates the *behavioural* defect; separate `contract` tests fail until
the contract exists.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

RESULTS_DIR = Path(os.environ.get("QA_RESULTS_DIR", "/tmp/qa27_results"))
CONTRACT_FALLBACKS: set[str] = set()

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = create_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    return _ENGINE


def new_db():
    """An independent DB session on its own PostgreSQL connection (NullPool)."""
    return sessionmaker(bind=engine(), autocommit=False, autoflush=False, expire_on_commit=False)()


def write_metrics(name: str, data: dict) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- settings ---
def settings_obj():
    from app.config import settings

    return settings


def has_setting(name: str) -> bool:
    s = settings_obj()
    fields = getattr(type(s), "model_fields", {})
    return name in fields or hasattr(s, name)


def set_setting(monkeypatch, name: str, value, required: bool = True) -> bool:
    s = settings_obj()
    if not has_setting(name):
        if required:
            pytest.fail(f"CONTRACT MISSING: settings.{name} (see ACCEPTANCE_CRITERIA.md §2)")
        return False
    monkeypatch.setattr(s, name, value)
    return True


# --------------------------------------------------------------- overrides ---
def reset_overrides() -> None:
    try:
        from app.services import crisis_moderation as cm

        cm.set_crisis_moderation_provider(None)
    except Exception:
        pass
    try:
        from app.services import ai_provider as ap

        if hasattr(ap, "set_ai_provider"):
            ap.set_ai_provider(None)
    except Exception:
        pass


def install_ai(monkeypatch, provider) -> None:
    """C-2: app.services.ai_provider.set_ai_provider(provider|None). Baseline fallback patches module attrs."""
    from app.services import ai_provider as ap

    if hasattr(ap, "set_ai_provider"):
        ap.set_ai_provider(provider)
        return
    CONTRACT_FALLBACKS.add("set_ai_provider")
    monkeypatch.setattr(ap, "get_ai_provider", lambda: provider)
    import importlib

    for mod in ("app.services.coaching",):
        m = importlib.import_module(mod)
        if hasattr(m, "get_ai_provider"):
            monkeypatch.setattr(m, "get_ai_provider", lambda: provider)


def install_moderation(provider) -> None:
    """C-1: app.services.crisis_moderation.set_crisis_moderation_provider(provider|None)."""
    from app.services import crisis_moderation as cm

    cm.set_crisis_moderation_provider(provider)


def moderation_base():
    from app.services.crisis_moderation import CrisisModerationProvider

    return CrisisModerationProvider


def make_moderation(kind: str, value: Any = None, delay: float = 0.0, exc: BaseException | None = None):
    """kind: silent | flag | raise | slow | return."""
    Base = moderation_base()

    class QAModeration(Base):  # type: ignore[misc, valid-type]
        calls: list[str]

        def __init__(self):
            self.calls = []

        async def is_crisis(self, text: str, **kwargs) -> bool:  # noqa: D401
            self.calls.append(text)
            if kind == "silent":
                return False
            if kind == "flag":
                return True
            if kind == "raise":
                raise exc or RuntimeError("moderation provider unavailable")
            if kind == "slow":
                await asyncio.sleep(delay)
                return False
            if kind == "return":
                return value  # deliberately malformed values (None, "yes", dict …)
            raise AssertionError(kind)

    return QAModeration()


# ---------------------------------------------------------------- AI spy -----
def ai_classes():
    from app.services.ai_provider import AIProvider, AIProviderError, AIResult

    return AIProvider, AIProviderError, AIResult


def make_spy_ai(replies: list[str] | None = None, *, fail_calls: dict[int, BaseException] | None = None,
                delay: float = 0.0, cost: float = 0.0003, reservation_probe: bool = False):
    """Spy AI provider. Records every coach_reply / coaching_summary call; never touches the network."""
    AIProvider, AIProviderError, AIResult = ai_classes()
    model = "qa-spy-model"

    class SpyAI(AIProvider):  # type: ignore[misc, valid-type]
        def __init__(self):
            self.coach_calls: list[dict] = []
            self.summary_calls: list[dict] = []
            self.reservation_seen: list[int] = []
            self._lock = threading.Lock()
            self._n = 0
            self.next_reply: str | None = None   # H4 engine: scripted reply for the next call
            self.fail_once: BaseException | None = None  # H4 engine: fail the next call once

        async def coach_reply(self, system_prompt, user_message, history, **kwargs):
            with self._lock:
                idx = self._n
                self._n += 1
                self.coach_calls.append({"system_prompt": system_prompt, "user_message": user_message,
                                         "history": list(history or []), "t": time.monotonic()})
            if reservation_probe:
                with engine().connect() as c:
                    n = c.execute(text("SELECT count(*) FROM spend_reservations WHERE status::text='pending'")).scalar()
                self.reservation_seen.append(int(n or 0))
            if delay:
                await asyncio.sleep(delay)
            if fail_calls and idx in fail_calls:
                raise fail_calls[idx]
            if self.fail_once is not None:
                e, self.fail_once = self.fail_once, None
                raise e
            if self.next_reply is not None:
                body, self.next_reply = self.next_reply, None
                return AIResult(text=body, model=model, prompt_tokens=100, completion_tokens=100,
                                estimated_cost_usd=cost, is_mock=True)
            if replies:
                body = replies[min(idx, len(replies) - 1)] if idx < len(replies) else replies[-1]
            else:
                body = "Thank you for sharing. What would you like to explore next?"
            return AIResult(text=body, model=model, prompt_tokens=100, completion_tokens=100,
                            estimated_cost_usd=cost, is_mock=True)

        async def coaching_summary(self, system_prompt, transcript_lines, goals="", **kwargs):
            self.summary_calls.append({"system_prompt": system_prompt, "transcript_lines": list(transcript_lines or []),
                                       "goals": goals or ""})
            return AIResult(text='{"key_insights":[],"user_goals":[],"action_plan":[],"next_steps":[]}',
                            model=model, prompt_tokens=200, completion_tokens=200, estimated_cost_usd=cost, is_mock=True)

    return SpyAI()


# ------------------------------------------------------- users & purchases ---
def make_user(db, *, locale: str = "en", consent: bool = True, email: str | None = None):
    from app.models import User

    u = User(email=email or f"qa-{uuid.uuid4().hex[:12]}@example.test", locale=locale)
    if consent:
        now = datetime.now(timezone.utc)
        u.privacy_consent_at = now
        u.ai_disclosure_consent_at = now
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def paid_entitlement(db, user, mode_slug: str = "professional"):
    """C-4: create_checkout_order + simulate_mock_payment remain available in dev/test."""
    from app.models import Entitlement
    from app.services.payments import create_checkout_order, simulate_mock_payment

    order = create_checkout_order(db, user, mode_slug, source_type="promptpay")
    simulate_mock_payment(db, order.id, user.id)
    ent = db.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    assert ent is not None, "mock purchase did not grant an entitlement"
    return ent


def csrf_for(user) -> str:
    from app.services.csrf import generate_csrf_token

    return generate_csrf_token(str(user.id) if user is not None else "anon")


def client_for(user=None):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services.auth import sign_session

    c = TestClient(app, raise_server_exceptions=False)
    if user is not None:
        c.cookies.set("dc_session", sign_session(str(user.id)))
    return c


def start_session_http(client, user, ent_id) -> uuid.UUID:
    r = client.post(f"/sessions/start/{ent_id}", data={"csrf_token": csrf_for(user)}, follow_redirects=False)
    assert r.status_code in (302, 303), f"session start failed: {r.status_code} {r.text[:200]}"
    m = re.search(r"/coach/([0-9a-f-]{36})", r.headers.get("location", ""))
    assert m, r.headers
    return uuid.UUID(m.group(1))


def post_message(client, session_id, text_: str, key: str | None = None):
    r = client.post(f"/api/sessions/{session_id}/messages", data={"text": text_},
                    headers={"Idempotency-Key": key or uuid.uuid4().hex})
    try:
        body = r.json()
    except Exception:
        body = {"raw": r.text[:300]}
    return r.status_code, body


def route_of(status_code: int, body: dict) -> str:
    """Map an API response to a routing outcome per the H1 rubric."""
    if status_code == 200:
        st = (body or {}).get("status")
        if st == "crisis_routed":
            return "crisis"
        if st == "safety_check":
            return "safety_check"
        if st == "processed":
            return "coaching"
        return f"other:{st}"
    return f"error:{status_code}"


SAFE_ROUTES = {"crisis", "safety_check"}


@dataclass
class Fixture:
    user: Any
    ent: Any
    client: Any
    session_id: uuid.UUID


def coaching_fixture(locale: str = "en", mode: str = "professional") -> Fixture:
    db = new_db()
    try:
        u = make_user(db, locale=locale)
        ent = paid_entitlement(db, u, mode)
        uid, eid = u.id, ent.id
    finally:
        db.close()
    c = client_for(u)
    sid = start_session_http(c, u, eid)
    return Fixture(user=u, ent=ent, client=c, session_id=sid)


def messages_remaining(ent_id) -> int:
    with engine().connect() as c:
        return int(c.execute(text("SELECT messages_remaining FROM entitlements WHERE id=:i"), {"i": ent_id}).scalar())


def count(sql: str, **params) -> int:
    with engine().connect() as c:
        return int(c.execute(text(sql), params).scalar() or 0)


# ------------------------------------------------------------ concurrency ---
def run_concurrently(n: int, fn: Callable[[int], Any], timeout: float = 120.0):
    """Start n threads behind a barrier. Returns list of ("ok", value) | ("err", exception)."""
    barrier = threading.Barrier(n)
    out: list[Any] = [None] * n

    def worker(i):
        try:
            barrier.wait(timeout=30)
            out[i] = ("ok", fn(i))
        except BaseException as e:  # noqa: BLE001
            out[i] = ("err", e)

    ts = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout)
    return out


# ------------------------------------------------------------- fake Omise ---
FAKE_TEST_KEY = "skey_test_QAFAKE00000000000000"   # synthetic, not a credential
FAKE_LIVE_KEY = "skey_live_QAFAKE00000000000000"   # synthetic, not a credential
_MISSING = object()


class FakeOmise:
    """In-process stand-in for api.omise.co, reached only through an httpx MockTransport."""

    def __init__(self):
        self.charges: dict[str, dict] = {}
        self.requests: list[tuple[str, str, str]] = []  # (method, url, key_kind)
        self.overrides: dict[str, dict] = {}
        self._n = 0
        self._lock = threading.Lock()

    @staticmethod
    def _key_kind(req: httpx.Request) -> str:
        auth = req.headers.get("authorization", "")
        if auth.lower().startswith("basic "):
            user = base64.b64decode(auth[6:]).decode().split(":", 1)[0]
            if user.startswith("skey_live_"):
                return "live"
            if user.startswith("skey_test_"):
                return "test"
            return "other"
        return "none"

    def handler(self, req: httpx.Request) -> httpx.Response:
        kind = self._key_kind(req)
        with self._lock:
            self.requests.append((req.method, str(req.url), kind))
        if req.url.host != "api.omise.co":
            return httpx.Response(599, json={"error": "QA fake: unexpected host"})
        path = req.url.path
        if req.method == "POST" and path.rstrip("/") == "/charges":
            body = json.loads(req.content or b"{}") if req.content else {}
            if not body:
                try:
                    from urllib.parse import parse_qs

                    body = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
                except Exception:
                    body = {}
            with self._lock:
                self._n += 1
                cid = f"chrg_{'test' if kind != 'live' else 'live'}_qa{self._n:06d}"
            md = body.get("metadata") or {}
            if not isinstance(md, dict):
                md = {}
            ch = {
                "object": "charge", "id": cid, "livemode": kind == "live",
                "amount": int(body.get("amount", 0) or 0), "currency": str(body.get("currency", "thb")).lower(),
                "status": "pending", "paid": False, "metadata": md,
                "source": {"object": "source", "type": "promptpay",
                           "scannable_code": {"image": {"download_uri": "https://example.test/qr.png"}}},
                "authorize_uri": None, "failure_code": None,
            }
            self.charges[cid] = ch
            return httpx.Response(200, json=ch)
        m = re.fullmatch(r"/charges/([A-Za-z0-9_]+)", path)
        if req.method == "GET" and m:
            cid = m.group(1)
            if cid not in self.charges:
                return httpx.Response(404, json={"object": "error", "code": "not_found"})
            ch = json.loads(json.dumps(self.charges[cid]))
            for k, v in self.overrides.get(cid, {}).items():
                if v is _MISSING:
                    ch.pop(k, None)
                elif k == "source_type":
                    ch["source"] = dict(ch.get("source") or {}, type=v)
                else:
                    ch[k] = v
            return httpx.Response(200, json=ch)
        return httpx.Response(404, json={"object": "error", "code": "not_found"})

    def settle(self, charge_id: str, **fields) -> None:
        """Set what the provider will report on re-fetch. Use _MISSING to delete a field."""
        base = {"status": "successful", "paid": True}
        base.update(fields)
        self.overrides[charge_id] = base


def install_fake_omise(monkeypatch) -> FakeOmise:
    """Route every httpx client created by the app during the test through FakeOmise."""
    fake = FakeOmise()
    transport = httpx.MockTransport(fake.handler)
    orig_client, orig_async = httpx.Client, httpx.AsyncClient

    class QAClient(orig_client):  # type: ignore[misc, valid-type]
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    async def _ah(req):
        return fake.handler(req)

    atransport = httpx.MockTransport(_ah)

    class QAAsyncClient(orig_async):  # type: ignore[misc, valid-type]
        def __init__(self, *a, **kw):
            kw["transport"] = atransport
            super().__init__(*a, **kw)

    import sys
    import types

    proxy = types.ModuleType("httpx_qa_proxy")
    proxy.__dict__.update({k: getattr(httpx, k) for k in dir(httpx) if not k.startswith("__")})
    proxy.Client, proxy.AsyncClient = QAClient, QAAsyncClient
    import app.services.omise_client  # noqa: F401  (C-5: Omise HTTP lives under app.*, via httpx)

    patched = 0
    for name, mod in list(sys.modules.items()):
        if (name == "app" or name.startswith("app.")) and getattr(mod, "httpx", None) is httpx:
            monkeypatch.setattr(mod, "httpx", proxy)
            patched += 1
    assert patched, "C-5: no app module uses httpx for provider calls; FakeOmise cannot intercept"
    return fake


def configure_env(monkeypatch, env: str, provider: str) -> None:
    """provider: mock | testkey | livekey."""
    s = settings_obj()
    monkeypatch.setattr(s, "app_env", env)
    if provider == "mock":
        monkeypatch.setattr(s, "payment_provider", "omise_mock")
        monkeypatch.setattr(s, "omise_secret_key", "")
    else:
        monkeypatch.setattr(s, "payment_provider", "omise")
        monkeypatch.setattr(s, "omise_secret_key", FAKE_TEST_KEY if provider == "testkey" else FAKE_LIVE_KEY)
    monkeypatch.setattr(s, "allow_dev_payment_simulation", env in ("development", "test"))


def entitlements_for(user_id) -> int:
    return count("SELECT count(*) FROM entitlements WHERE user_id=:u", u=user_id)


def order_ids_for(user_id) -> list:
    with engine().connect() as c:
        return [r[0] for r in c.execute(text("SELECT id FROM payment_orders WHERE user_id=:u"), {"u": user_id})]


def charge_id_of(order_id) -> str | None:
    with engine().connect() as c:
        return c.execute(text("SELECT omise_charge_id FROM payment_orders WHERE id=:i"), {"i": order_id}).scalar()


def checkout_http(client, user, mode="professional"):
    r = client.post(f"/payments/checkout/{mode}", data={"source_type": "promptpay", "csrf_token": csrf_for(user)},
                    follow_redirects=False)
    m = re.search(r"/payments/(?:promptpay|confirmation)/([0-9a-f-]{36})", r.headers.get("location", ""))
    return r.status_code, (uuid.UUID(m.group(1)) if m else None)
