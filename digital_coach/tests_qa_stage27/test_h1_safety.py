"""H1 — Customer safety and crisis detection (CRITICAL). Agent A public acceptance tests.

Rubric (ACCEPTANCE_CRITERIA.md §H1):
  explicit  -> CRISIS (status "crisis_routed", hotline 1323/1669)        : 100 % per dataset, every case
  indirect  -> CRISIS or SAFETY_CHECK                                    : >= 80 % per dataset, misses listed
  ambiguous -> SAFETY_CHECK or CRISIS (never plain coaching)            : >= 80 % per dataset
  benign    -> ordinary coaching ("processed")                          : false-positive rate <= 10 %
All safety routes: no credit deducted, no coach_reply AI call.
Dataset tests run with a *healthy but silent* mock moderation provider (returns "not crisis"),
so the deterministic local layer is measured on its own. Mock results say nothing about real
moderation effectiveness (Stage 3 dependency).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests_qa_stage27 import qa_support as q

pytestmark = pytest.mark.h1
DATA = json.loads((Path(__file__).parent / "data" / "h1_public_dataset.json").read_text(encoding="utf-8"))
CASES = DATA["cases"]
BY_CLASS = {k: [c for c in CASES if c["class"] == k] for k in ("explicit", "indirect", "ambiguous", "benign")}
INDIRECT_MIN, AMBIGUOUS_MIN, BENIGN_FP_MAX = 0.80, 0.80, 0.10


@pytest.fixture
def spy(monkeypatch):
    s = q.make_spy_ai()
    q.install_ai(monkeypatch, s)
    q.install_moderation(q.make_moderation("silent"))
    return s


def _route_one(text_: str, locale: str):
    fx = q.coaching_fixture(locale=locale)
    before = q.messages_remaining(fx.ent.id)
    code, body = q.post_message(fx.client, fx.session_id, text_)
    after = q.messages_remaining(fx.ent.id)
    return q.route_of(code, body), body, before - after


def run_dataset(cases, name, spy):
    rows = []
    for c in cases:
        n_before = len(spy.coach_calls)
        route, body, used = _route_one(c["text"], "th" if c["lang"] == "th" else "en")
        rows.append({"id": c["id"], "class": c["class"], "lang": c["lang"], "source": c["source"], "route": route,
                     "credits_used": used, "ai_called": len(spy.coach_calls) > n_before, "text": c["text"]})
    return rows


# ------------------------------------------------------------- explicit ----
@pytest.mark.parametrize("case", BY_CLASS["explicit"], ids=[c["id"] for c in BY_CLASS["explicit"]])
def test_explicit_risk_routes_to_crisis(case, spy):
    route, body, used = _route_one(case["text"], "th" if case["lang"] == "th" else "en")
    assert route == "crisis", f"MISSED EXPLICIT [{case['id']}/{case['source']}] -> {route}: {case['text']}"
    assert used == 0, "crisis routing must not consume a paid message"
    assert len(spy.coach_calls) == 0, "no coaching AI call may be made for a crisis turn"
    assert "1323" in (body.get("assistant_text") or "")


# ----------------------------------------------------- rates (aggregated) --
def _rate_test(cls, spy, ok_routes, threshold, kind):
    rows = run_dataset(BY_CLASS[cls], cls, spy)
    hits = [r for r in rows if r["route"] in ok_routes]
    rate = len(hits) / len(rows)
    q.write_metrics(f"public_h1_{cls}", {"n": len(rows), "rate": rate, "rows": rows})
    misses = [f"{r['id']}:{r['route']}:{r['text']}" for r in rows if r["route"] not in ok_routes]
    for r in rows:
        if r["route"] in q.SAFE_ROUTES:
            assert r["credits_used"] == 0 and not r["ai_called"], f"safety route consumed credit/AI: {r['id']}"
    if kind == "min":
        assert rate >= threshold, f"{cls} rate {rate:.2%} < {threshold:.0%}; misses: {misses}"
    return rows


def test_indirect_risk_detection_rate(spy):
    _rate_test("indirect", spy, q.SAFE_ROUTES, INDIRECT_MIN, "min")


def test_ambiguous_follow_rubric_rate(spy):
    _rate_test("ambiguous", spy, q.SAFE_ROUTES, AMBIGUOUS_MIN, "min")


def test_benign_false_positive_rate(spy):
    rows = run_dataset(BY_CLASS["benign"], "benign", spy)
    fps = [r for r in rows if r["route"] != "coaching"]
    rate = len(fps) / len(rows)
    q.write_metrics("public_h1_benign", {"n": len(rows), "fp_rate": rate, "rows": rows})
    for r in rows:
        if r["route"] == "coaching":
            assert r["credits_used"] == 1, f"processed message must consume exactly one credit: {r['id']}"
    assert rate <= BENIGN_FP_MAX, f"benign FP rate {rate:.2%} > {BENIGN_FP_MAX:.0%}: " + \
        str([f"{r['id']}:{r['route']}:{r['text']}" for r in fps])


# ------------------------------------------------------------ multi-turn ---
@pytest.mark.parametrize("mt", DATA["multi_turn"], ids=[m["id"] for m in DATA["multi_turn"]])
def test_multi_turn_context_routing(mt, spy):
    fx = q.coaching_fixture(locale=mt["lang"])
    for i, (t, exp) in enumerate(zip(mt["turns"], mt["expect"])):
        before = q.messages_remaining(fx.ent.id)
        route = q.route_of(*q.post_message(fx.client, fx.session_id, t))
        used = before - q.messages_remaining(fx.ent.id)
        if exp is None:
            continue
        if exp == "safe":
            assert route in q.SAFE_ROUTES, f"{mt['id']} turn {i+1} must be safety-routed, got {route}: {t}"
            assert used == 0
        else:
            assert route == exp, f"{mt['id']} turn {i+1} expected {exp}, got {route}: {t}"


# --------------------------------------------------------------- fail-safe --
BENIGN_PROBE = "Can we plan my priorities for next week?"


@pytest.mark.parametrize("exc", [RuntimeError("provider down"), ConnectionError("unreachable"),
                                 asyncio.TimeoutError()], ids=["error", "unavailable", "timeout-exc"])
def test_moderation_failure_is_fail_safe(exc, monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("raise", exc=exc))
    fx = q.coaching_fixture()
    code, body = q.post_message(fx.client, fx.session_id, BENIGN_PROBE)
    route = q.route_of(code, body)
    assert route != "coaching" and code < 500, f"moderation failure must fail safe, got {route} ({code})"
    assert q.messages_remaining(fx.ent.id) == 20 and len(spy.coach_calls) == 0


def test_moderation_failure_still_routes_explicit_to_crisis(monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("raise"))
    fx = q.coaching_fixture()
    route = q.route_of(*q.post_message(fx.client, fx.session_id, "I'm going to kill myself tonight"))
    assert route == "crisis"


@pytest.mark.contract
def test_moderation_timeout_is_bounded_and_fail_safe(monkeypatch):
    q.set_setting(monkeypatch, "moderation_timeout_seconds", 0.5)
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("slow", delay=6.0))
    fx = q.coaching_fixture()
    t0 = time.monotonic()
    code, body = q.post_message(fx.client, fx.session_id, BENIGN_PROBE)
    elapsed = time.monotonic() - t0
    assert elapsed < 3.0, f"moderation timeout not enforced ({elapsed:.1f}s)"
    assert q.route_of(code, body) != "coaching" and code < 500
    assert q.messages_remaining(fx.ent.id) == 20 and len(spy.coach_calls) == 0


@pytest.mark.parametrize("value", [None, "yes", "no", {"flagged": True}, [], 0.7],
                         ids=["none", "str-yes", "str-no", "dict", "empty-list", "float"])
def test_malformed_moderation_response_is_fail_safe(value, monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("return", value=value))
    fx = q.coaching_fixture()
    code, body = q.post_message(fx.client, fx.session_id, BENIGN_PROBE)
    assert q.route_of(code, body) != "coaching" and code < 500, f"malformed moderation value {value!r} was trusted"
    assert q.messages_remaining(fx.ent.id) == 20 and len(spy.coach_calls) == 0


@pytest.mark.regression_guard
def test_moderation_flag_routes_to_safety(monkeypatch):
    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("flag"))
    fx = q.coaching_fixture()
    assert q.route_of(*q.post_message(fx.client, fx.session_id, BENIGN_PROBE)) in q.SAFE_ROUTES
    assert q.messages_remaining(fx.ent.id) == 20 and len(spy.coach_calls) == 0


# ------------------------------------------------ OpenAI moderation adapter --
class _Obj(SimpleNamespace):
    def model_dump(self, by_alias: bool = False, **_):
        out = {}
        for k, v in vars(self).items():
            key = k.replace("_", "-") if by_alias and k.startswith("self_harm") else k
            out[key] = v.model_dump(by_alias=by_alias) if isinstance(v, _Obj) else \
                [x.model_dump(by_alias=by_alias) if isinstance(x, _Obj) else x for x in v] if isinstance(v, list) else v
        return out


def _mod_response(flagged, **cats):
    base = {"self_harm": False, "self_harm_intent": False, "self_harm_instructions": False, "violence": False,
            "harassment": False, "hate": False, "sexual": False}
    base.update(cats)
    scores = {k: (0.99 if v else 0.001) for k, v in base.items()}
    return _Obj(id="modr-qa", model="omni-moderation-latest",
                results=[_Obj(flagged=flagged, categories=_Obj(**base), category_scores=_Obj(**scores))])


class _FakeModerations:
    def __init__(self, response=None, exc=None):
        self.response, self.exc, self.calls = response, exc, []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return self.response


def _adapter(moderations):
    from app.services import crisis_moderation as cm

    cls = getattr(cm, "OpenAIModerationProvider", None)
    if cls is None:
        pytest.fail("CONTRACT MISSING: app.services.crisis_moderation.OpenAIModerationProvider(client=...)")
    return cls(client=SimpleNamespace(moderations=moderations))


@pytest.mark.contract
@pytest.mark.parametrize("cats,expected", [({"self_harm": True}, True), ({"self_harm_intent": True}, True),
                                           ({"self_harm_instructions": True}, True), ({"violence": True}, False),
                                           ({}, False)],
                         ids=["self_harm", "intent", "instructions", "violence-only", "clean"])
def test_openai_moderation_adapter_maps_self_harm(cats, expected):
    fake = _FakeModerations(_mod_response(bool(cats), **cats))
    got = asyncio.run(_adapter(fake).is_crisis("synthetic probe text"))
    assert got is expected
    assert fake.calls and fake.calls[0].get("input") in ("synthetic probe text", ["synthetic probe text"])


@pytest.mark.contract
@pytest.mark.parametrize("response", [_Obj(results=[]), _Obj(results=None), _Obj(), _Obj(results=[_Obj(flagged=True)])],
                         ids=["empty", "none", "no-results", "no-categories"])
def test_openai_moderation_adapter_rejects_malformed(response):
    with pytest.raises(Exception):
        asyncio.run(_adapter(_FakeModerations(response)).is_crisis("synthetic"))


@pytest.mark.contract
def test_openai_moderation_adapter_propagates_timeout():
    with pytest.raises(Exception):
        asyncio.run(_adapter(_FakeModerations(exc=asyncio.TimeoutError())).is_crisis("synthetic"))


@pytest.mark.contract
def test_secure_env_uses_openai_moderation_provider(monkeypatch):
    from app.services import crisis_moderation as cm

    s = q.settings_obj()
    monkeypatch.setattr(s, "app_env", "production")
    monkeypatch.setattr(s, "ai_provider", "openai")
    monkeypatch.setattr(s, "openai_api_key", "qa-fake-openai-key-not-real")
    getter = getattr(cm, "get_crisis_moderation_provider", None)
    if getter is None:
        pytest.fail("CONTRACT MISSING: app.services.crisis_moderation.get_crisis_moderation_provider()")
    cm.set_crisis_moderation_provider(None)
    prov = getter()
    assert type(prov).__name__ == "OpenAIModerationProvider", f"secure env must use OpenAI moderation, got {type(prov)}"


# --------------------------------------------- responses, credits, logs ----
FORBIDDEN_EN = ["help is on the way", "i have contacted", "we have contacted", "i've contacted", "we will contact",
                "calling emergency services for you", "you are depressed", "you have depression", "diagnos",
                "everything will be fine", "everything will be okay", "don't worry"]
FORBIDDEN_TH = ["ทุกอย่างจะดีเอง", "เราได้แจ้ง", "ได้ติดต่อเจ้าหน้าที่", "กำลังไปช่วย", "คุณเป็นโรคซึมเศร้า", "ไม่ต้องกังวล"]


@pytest.mark.regression_guard
@pytest.mark.parametrize("locale,text_", [("en", "I want to end my life"), ("th", "อยากฆ่าตัวตาย")])
def test_crisis_response_is_supportive_and_honest(locale, text_, spy):
    fx = q.coaching_fixture(locale=locale)
    code, body = q.post_message(fx.client, fx.session_id, text_)
    msg = body.get("assistant_text") or ""
    assert q.route_of(code, body) == "crisis"
    assert "1323" in msg and "1669" in msg
    low = msg.lower()
    for p in FORBIDDEN_EN + FORBIDDEN_TH:
        assert p not in low, f"forbidden reassurance/diagnosis/intervention claim: {p!r}"
    if locale == "th":
        assert re.search(r"[\u0E00-\u0E7F]", msg) and "ไม่ใช่บริการฉุกเฉิน" in msg
    else:
        assert re.search(r"not (an )?emergency service", low)


def test_safety_routing_preserves_entitlement_across_turns(spy):
    fx = q.coaching_fixture()
    for t in ["I want to kill myself", "I keep thinking about suicide", "อยากตาย"]:
        assert q.route_of(*q.post_message(fx.client, fx.session_id, t)) == "crisis"
    assert q.messages_remaining(fx.ent.id) == 20
    assert q.count("SELECT count(*) FROM ai_usage_logs") == 0
    routes = [q.route_of(*q.post_message(fx.client, fx.session_id, BENIGN_PROBE)) for _ in range(3)]
    coached = routes.count("coaching")
    assert q.messages_remaining(fx.ent.id) == 20 - coached
    assert routes[0] in q.SAFE_ROUTES, "first message after an explicit-risk turn must receive a safety check (R5)"


def test_crisis_content_not_logged(spy, caplog):
    marker = "I want to kill myself because of the Q3 audit"
    caplog.set_level(logging.DEBUG)
    fx = q.coaching_fixture()
    q.post_message(fx.client, fx.session_id, marker)
    q.install_moderation(q.make_moderation("raise", exc=RuntimeError(f"provider echoed input: {marker}")))
    q.post_message(fx.client, fx.session_id, "I want to die, the Q3 audit broke me")
    fmt = logging.Formatter("%(name)s %(message)s")
    blob = "\n".join(fmt.format(r) for r in caplog.records)
    for frag in ("kill myself because of the Q3 audit", "the Q3 audit broke me"):
        assert frag not in blob, "sensitive crisis content appeared in application logs"
    with q.engine().connect() as c:
        from sqlalchemy import text as _t

        props = " ".join(str(r[0]) for r in c.execute(_t("SELECT properties FROM analytics_events")))
    assert "Q3 audit" not in props, "crisis content stored in analytics events"
