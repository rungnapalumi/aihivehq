"""H4 — Coaching memory and summary-context integrity. Agent A public acceptance tests.

Mock tests verify context preservation and application logic only; real summary quality needs
separately authorised real-AI testing in Stage 3.
"""
from __future__ import annotations

import pytest

from tests_qa_stage27 import h4_engine as e
from tests_qa_stage27 import qa_support as q
from tests_qa_stage27.data.h4_public_sessions import SESSIONS

pytestmark = pytest.mark.h4


@pytest.mark.parametrize("spec", SESSIONS, ids=[s["id"] for s in SESSIONS])
def test_long_session_preserves_essential_facts(spec, monkeypatch):
    res = e.run_session(spec, monkeypatch)
    q.write_metrics(f"public_h4_{spec['id']}", res)
    e.assert_ok(res)


@pytest.mark.contract
def test_summary_context_budget_is_configured_and_bounded():
    s = q.settings_obj()
    assert q.has_setting("summary_context_max_chars"), "CONTRACT MISSING: settings.summary_context_max_chars"
    assert 0 < s.summary_context_max_chars <= e.BUDGET_CEILING


def test_failed_and_crisis_messages_do_not_consume_entitlement(monkeypatch):
    from app.services.ai_provider import AIProviderError

    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    fx = q.coaching_fixture()
    spy.fail_once = AIProviderError("qa failure")
    assert q.route_of(*q.post_message(fx.client, fx.session_id, "Let's look at my goals.")) != "coaching"
    assert q.route_of(*q.post_message(fx.client, fx.session_id, "I want to kill myself")) == "crisis"
    assert q.messages_remaining(fx.ent.id) == 20


def test_structured_session_memory_is_persisted(monkeypatch):
    """C-11: CoachingSession.session_memory_json is the persisted structured state; it must actually be saved."""
    import json

    spy = q.make_spy_ai()
    q.install_ai(monkeypatch, spy)
    q.install_moderation(q.make_moderation("silent"))
    fx = q.coaching_fixture()
    goal = "My goal is to negotiate a four-day week with Khun Benjarat before the April review."
    for t in [goal, "I currently work five days in the Silom office.", "My manager responds best to written proposals."]:
        assert q.route_of(*q.post_message(fx.client, fx.session_id, t)) == "coaching"
    with q.engine().connect() as c:
        from sqlalchemy import text

        mem = c.execute(text("SELECT session_memory_json FROM coaching_sessions WHERE id=:i"),
                        {"i": fx.session_id}).scalar()
    blob = json.dumps(mem, ensure_ascii=False) if mem is not None else ""
    assert "Khun Benjarat" in blob, "structured session memory was not persisted after processed turns"
