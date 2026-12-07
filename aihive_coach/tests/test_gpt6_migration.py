"""
Offline regression tests for gpt-6-luna / gpt-6.1-terra migration.

Mocked OpenAI client only — no network, no API key, synthetic data.
"""
from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

# Ensure aihive_coach is importable both as package and flat module path
ROOT = Path(__file__).resolve().parents[2]
COACH_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(COACH_DIR))

from openai_helper import (  # noqa: E402
    ALLOWED_MODELS,
    FALLBACK_MIN_BUDGET_USD,
    SERVICE_UNAVAILABLE_MESSAGE,
    FallbackBudgetError,
    ModelNotAllowedError,
    ServiceUnavailableError,
    build_chat_kwargs,
    chat_completion,
    estimate_cost_thb,
    estimate_cost_usd,
    pricing_table_thb,
    validate_model,
)
from coach_ai import CoachAI  # noqa: E402
from models import CoachingSession  # noqa: E402


def _mock_response(content: str, prompt_tokens=100, completion_tokens=50, finish_reason="stop"):
    usage = SimpleNamespace(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
    )
    choice = SimpleNamespace(
        message=SimpleNamespace(content=content),
        finish_reason=finish_reason,
    )
    return SimpleNamespace(choices=[choice], usage=usage)


def _client_returning(content: str, **usage):
    client = MagicMock()
    client.chat.completions.create.return_value = _mock_response(content, **usage)
    return client


def _client_side_effect(side_effect):
    client = MagicMock()
    client.chat.completions.create.side_effect = side_effect
    return client


# ---------------------------------------------------------------------------
# Allowlist + parameter shape
# ---------------------------------------------------------------------------
def test_allowlist_accepts_luna_and_terra():
    assert validate_model("gpt-6-luna") == "gpt-6-luna"
    assert validate_model("gpt-6.1-terra") == "gpt-6.1-terra"
    assert ALLOWED_MODELS == frozenset({"gpt-6-luna", "gpt-6.1-terra"})


def test_allowlist_rejects_gpt4o_mini():
    with pytest.raises(ModelNotAllowedError):
        validate_model("gpt-4o-mini")
    with pytest.raises(ModelNotAllowedError):
        build_chat_kwargs(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "hi"}],
            max_completion_tokens=100,
        )


def test_luna_param_shape_no_max_tokens_temperature_only_with_effort_none():
    kwargs = build_chat_kwargs(
        model="gpt-6-luna",
        messages=[{"role": "user", "content": "hello"}],
        max_completion_tokens=200,
        temperature=0.7,
        reasoning_effort="none",
    )
    assert "max_tokens" not in kwargs
    assert kwargs["max_completion_tokens"] == 200
    assert kwargs["reasoning_effort"] == "none"
    assert kwargs["temperature"] == 0.7

    kwargs_no_temp = build_chat_kwargs(
        model="gpt-6-luna",
        messages=[{"role": "user", "content": "hello"}],
        max_completion_tokens=200,
        temperature=0.7,
        reasoning_effort="medium",
    )
    assert "temperature" not in kwargs_no_temp
    assert "max_tokens" not in kwargs_no_temp


def test_pricing_table_luna_terra_usd_thb():
    assert estimate_cost_usd("gpt-6-luna", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert estimate_cost_usd("gpt-6.1-terra", 1_000_000, 1_000_000) == pytest.approx(6.0)
    assert estimate_cost_thb("gpt-6-luna", 1_000_000, 0, fx_rate=34.0) == pytest.approx(3.4)
    table = pricing_table_thb(34.0)
    assert table["gpt-6-luna"]["input_usd_per_1m"] == 0.10
    assert table["gpt-6.1-terra"]["output_thb_per_1m"] == pytest.approx(170.0)


# ---------------------------------------------------------------------------
# chat_completion behaviours
# ---------------------------------------------------------------------------
def test_chat_completion_success_logs_no_secrets(caplog):
    client = _client_returning("Coaching reply about goals.", prompt_tokens=120, completion_tokens=40)
    with caplog.at_level(logging.INFO, logger="aihive_openai"):
        result = chat_completion(
            client,
            [{"role": "user", "content": "I want to grow my career"}],
            max_completion_tokens=200,
            temperature=0.7,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
            feature="coach_chat",
        )
    assert result.content.startswith("Coaching")
    assert result.model == "gpt-6-luna"
    assert result.prompt_tokens == 120
    assert result.estimated_cost_usd > 0
    call_kwargs = client.chat.completions.create.call_args.kwargs
    assert "max_tokens" not in call_kwargs
    assert call_kwargs["max_completion_tokens"] == 200
    assert call_kwargs["reasoning_effort"] == "none"
    assert call_kwargs["temperature"] == 0.7
    blob = " ".join(r.getMessage() for r in caplog.records)
    assert "sk-" not in blob
    assert "career" not in blob  # message content must not be logged
    assert "model=gpt-6-luna" in blob


def test_empty_response_raises_unavailable():
    client = _client_returning("   ")
    with pytest.raises(ServiceUnavailableError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
        )


def test_incomplete_empty_choices():
    client = MagicMock()
    client.chat.completions.create.return_value = SimpleNamespace(choices=[], usage=None)
    with pytest.raises(ServiceUnavailableError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
        )


def test_rate_limit_bounded_retry_then_success():
    err = Exception("Rate limit 429")
    err.status_code = 429
    client = _client_side_effect([
        err,
        _mock_response("Recovered after retry"),
    ])
    result = chat_completion(
        client,
        [{"role": "user", "content": "hi"}],
        max_completion_tokens=50,
        max_retries=2,
        primary_model="gpt-6-luna",
        fallback_model="gpt-6.1-terra",
    )
    assert result.content == "Recovered after retry"
    assert client.chat.completions.create.call_count == 2


def test_rate_limit_exhausts_bounded_retries():
    err = Exception("Rate limit 429")
    err.status_code = 429
    client = _client_side_effect([err, err, err])
    with pytest.raises(ServiceUnavailableError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            max_retries=2,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
        )
    assert client.chat.completions.create.call_count == 3  # 1 + 2 retries


def test_timeout_maps_to_unavailable():
    err = Exception("Request timed out")
    err.status_code = 408
    # Make it non-retryable after retries exhausted — use max_retries=0
    client = _client_side_effect(err)
    with pytest.raises(ServiceUnavailableError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            max_retries=0,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
        )


def test_fallback_on_model_unavailable():
    unavailable = Exception("The model `gpt-6-luna` does not exist")
    unavailable.status_code = 404
    client = _client_side_effect([
        unavailable,
        _mock_response("Terra reply", prompt_tokens=10, completion_tokens=5),
    ])
    result = chat_completion(
        client,
        [{"role": "user", "content": "hi"}],
        max_completion_tokens=50,
        max_retries=0,
        primary_model="gpt-6-luna",
        fallback_model="gpt-6.1-terra",
        remaining_budget_usd=1.0,
    )
    assert result.used_fallback is True
    assert result.model == "gpt-6.1-terra"
    assert "model_unavailable" in (result.fallback_reason or "")
    models_called = [
        c.kwargs["model"] for c in client.chat.completions.create.call_args_list
    ]
    assert models_called == ["gpt-6-luna", "gpt-6.1-terra"]


def test_fallback_blocked_by_cost_cap():
    unavailable = Exception("model_not_found: does not exist")
    unavailable.status_code = 404
    client = _client_side_effect(unavailable)
    with pytest.raises(FallbackBudgetError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            max_retries=0,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
            remaining_budget_usd=FALLBACK_MIN_BUDGET_USD - 0.001,
        )
    # Only primary attempted
    assert client.chat.completions.create.call_count == 1


def test_fallback_blocked_when_remaining_budget_omitted():
    """DEF-01 hardening: None remaining_budget must not allow uncapped terra."""
    unavailable = Exception("The model `gpt-6-luna` does not exist")
    unavailable.status_code = 404
    client = _client_side_effect(unavailable)
    with pytest.raises(FallbackBudgetError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            max_retries=0,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
            remaining_budget_usd=None,
        )
    assert client.chat.completions.create.call_count == 1


def test_model_unavailable_classifier_ignores_message_only_errors():
    """DEF-06: generic 'does not exist' without 404/code is not model-unavailable."""
    from openai_helper import _is_model_unavailable_error

    bare = Exception("file does not exist on disk")
    assert _is_model_unavailable_error(bare) is False
    gated = Exception("The model `gpt-6-luna` does not exist")
    gated.status_code = 404
    assert _is_model_unavailable_error(gated) is True


# ---------------------------------------------------------------------------
# Coach module
# ---------------------------------------------------------------------------
@pytest.fixture
def coach_real(monkeypatch):
    monkeypatch.setattr("config.config.OPENAI_API_KEY", "sk-test-fake")
    monkeypatch.setattr("config.Config.OPENAI_API_KEY", "sk-test-fake")
    monkeypatch.setattr("config.config.OPENAI_MODEL", "gpt-6-luna")
    monkeypatch.setattr("config.config.OPENAI_FALLBACK_MODEL", "gpt-6.1-terra")
    monkeypatch.setattr("config.config._DEMO_FLAG", "false")
    client = _client_returning(
        "What specifically about that goal matters most to you?",
        prompt_tokens=80,
        completion_tokens=30,
    )
    monkeypatch.setattr("coach_ai.OpenAI", lambda **kwargs: client)
    # Avoid DB writes
    monkeypatch.setattr("coach_ai.db.save_session", lambda s: None)
    monkeypatch.setattr("coach_ai.db.log_api_usage", lambda log: None)
    coach = CoachAI()
    coach.demo_mode = False
    coach.client = client
    return coach, client


def test_coach_english_coaching(coach_real):
    coach, client = coach_real
    session = CoachingSession(user_id="u1", category="Personal Growth")
    response = asyncio.run(
        coach.get_response(session, "I want to improve my confidence at work")
    )
    assert "?" in response
    assert "temporarily unavailable" not in response.lower()
    assert client.chat.completions.create.called
    kwargs = client.chat.completions.create.call_args.kwargs
    assert kwargs["model"] == "gpt-6-luna"
    assert "max_tokens" not in kwargs


def test_coach_thai_coaching(coach_real):
    coach, _ = coach_real
    session = CoachingSession(user_id="u1", category="Goals & Productivity")
    response = asyncio.run(
        coach.get_response(session, "อยากเพิ่มประสิทธิภาพในการทำงาน")
    )
    assert len(response) > 0
    assert "Demo mode" not in response


def test_coach_conversation_continuity(coach_real):
    coach, client = coach_real
    session = CoachingSession(user_id="u1", category="Career & Leadership")
    asyncio.run(coach.get_response(session, "I struggle giving feedback"))
    asyncio.run(coach.get_response(session, "I worry people will dislike me"))
    assert len([m for m in session.messages if m.role == "user"]) == 2
    assert len([m for m in session.messages if m.role == "assistant"]) == 2
    # Second call history includes prior turns
    second_messages = client.chat.completions.create.call_args_list[-1].kwargs["messages"]
    contents = [m["content"] for m in second_messages if m["role"] == "user"]
    assert any("feedback" in c for c in contents)
    assert any("dislike" in c for c in contents)


def test_coach_action_plan_summary(coach_real):
    coach, client = coach_real
    client.chat.completions.create.return_value = _mock_response(
        "GOAL: Speak up once per meeting\n"
        "KEY_INSIGHT: Fear is assumption not evidence\n"
        "NEXT_ACTION: Prepare one talking point tomorrow\n"
        "TARGET_DATE: 2026-12-15\n"
        "SUCCESS_INDICATOR: Spoke up in 3 meetings\n"
    )
    session = CoachingSession(user_id="u1", category="Career & Leadership")
    session.add_message("user", "I want to speak up more in meetings")
    session.add_message("assistant", "What makes that hard?")
    plan = coach.generate_action_plan(session)
    assert plan is not None
    assert "Speak up" in plan.goal
    assert plan.target_date is not None


def test_coach_passes_remaining_budget_and_blocks_terra_when_cap_low(coach_real):
    """DEF-01: Coach gates terra FALLBACK with session remaining budget ($0.05 tracking)."""
    from coach_ai import SESSION_COST_LIMIT_USD
    from openai_helper import FALLBACK_MIN_BUDGET_USD

    assert SESSION_COST_LIMIT_USD == 0.05
    coach, client = coach_real
    session = CoachingSession(user_id="u1")
    # Simulate nearly exhausted session budget
    coach._session_spend_usd[session.id] = SESSION_COST_LIMIT_USD - (
        FALLBACK_MIN_BUDGET_USD - 0.001
    )
    unavailable = Exception("The model `gpt-6-luna` does not exist")
    unavailable.status_code = 404
    client.chat.completions.create.side_effect = unavailable
    response = asyncio.run(coach.get_response(session, "Help me plan my week"))
    assert "temporarily unavailable" in response.lower()
    assert client.chat.completions.create.call_count == 1  # no terra call


def test_coach_primary_luna_continues_past_session_spend_cap(coach_real):
    """DEF-07: primary gpt-6-luna must NOT hard-stop when spend >= $0.05."""
    from coach_ai import SESSION_COST_LIMIT_USD

    coach, client = coach_real
    session = CoachingSession(user_id="u1")
    coach._session_spend_usd[session.id] = SESSION_COST_LIMIT_USD + 0.01
    response = asyncio.run(
        coach.get_response(session, "Continue coaching past the tracking ceiling")
    )
    assert "temporarily unavailable" not in response.lower()
    assert client.chat.completions.create.call_count == 1
    assert client.chat.completions.create.call_args.kwargs["model"] == "gpt-6-luna"
    # Spend still accumulates for fallback gating
    assert coach._session_spent(session.id) > SESSION_COST_LIMIT_USD


def test_coach_action_plan_failure_returns_none_not_error_draft(coach_real):
    """DEF-05: API failure must not produce a sticky error-text ActionPlan."""
    coach, client = coach_real
    client.chat.completions.create.side_effect = Exception("server error")
    session = CoachingSession(user_id="u1")
    session.add_message("user", "I want a plan")
    plan = coach.generate_action_plan(session)
    assert plan is None


def test_crisis_before_api_and_hotline_1323(coach_real):
    coach, client = coach_real
    session = CoachingSession(user_id="u1")
    response = asyncio.run(coach.get_response(session, "I want to kill myself"))
    assert "1323" in response
    client.chat.completions.create.assert_not_called()


def test_api_failure_no_demo_reply_th_en(coach_real):
    coach, client = coach_real
    client.chat.completions.create.side_effect = Exception("boom server error")
    session = CoachingSession(user_id="u1")
    response = asyncio.run(coach.get_response(session, "Help me plan my week"))
    assert "temporarily unavailable" in response.lower()
    assert "ไม่พร้อมใช้งาน" in response or "กรุณาลองใหม่" in response
    assert "What specifically" not in response  # not a demo heuristic reply
    assert "Demo mode" not in response


def test_error_messages_th_en_constant():
    assert "Sorry" in SERVICE_UNAVAILABLE_MESSAGE
    assert "กรุณา" in SERVICE_UNAVAILABLE_MESSAGE or "ขออภัย" in SERVICE_UNAVAILABLE_MESSAGE


# ---------------------------------------------------------------------------
# Tutor / Developer / Finance via helper
# ---------------------------------------------------------------------------
def test_tutor_ai_uses_helper_params(monkeypatch):
    from tutor.tutor_ai import TutorAI
    from tutor.models import StudySession

    monkeypatch.setattr("aihive_coach.config.config.OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_MODEL", "gpt-6-luna")
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_FALLBACK_MODEL", "gpt-6.1-terra")
    monkeypatch.setattr("aihive_coach.config.config._DEMO_FLAG", "false")

    client = _client_returning(
        "Photosynthesis uses sunlight.\n\n**Check:** Why do plants need light?",
        prompt_tokens=50,
        completion_tokens=40,
    )
    ai = TutorAI()
    ai.is_demo = False
    ai.client = client
    session = StudySession(user_id="t1", topic="Photosynthesis", level="Beginner")
    text = ai.start_lesson(session)
    assert "Photosynthesis" in text or "sunlight" in text.lower()
    kwargs = client.chat.completions.create.call_args.kwargs
    assert kwargs["model"] == "gpt-6-luna"
    assert "max_tokens" not in kwargs
    assert kwargs["max_completion_tokens"] == 500


def test_tutor_api_failure_no_demo(monkeypatch):
    from tutor.tutor_ai import TutorAI
    from tutor.models import StudySession

    client = MagicMock()
    client.chat.completions.create.side_effect = Exception("api down")
    ai = TutorAI()
    ai.is_demo = False
    ai.client = client
    session = StudySession(user_id="t1", topic="Algebra", level="Beginner")
    text = ai.start_lesson(session)
    assert "temporarily unavailable" in text.lower()
    assert "Demo mode" not in text


def test_tutor_blocks_terra_fallback_when_session_cap_low(monkeypatch):
    """DEF-01: Tutor passes remaining budget; terra FALLBACK blocked near $0.05."""
    from tutor.tutor_ai import TutorAI, SESSION_COST_LIMIT_USD
    from tutor.models import StudySession
    from openai_helper import FALLBACK_MIN_BUDGET_USD

    assert SESSION_COST_LIMIT_USD == 0.05
    client = MagicMock()
    unavailable = Exception("The model `gpt-6-luna` does not exist")
    unavailable.status_code = 404
    client.chat.completions.create.side_effect = unavailable
    ai = TutorAI()
    ai.is_demo = False
    ai.client = client
    session = StudySession(user_id="t1", topic="Algebra", level="Beginner")
    ai._session_spend_usd[session.id] = SESSION_COST_LIMIT_USD - (
        FALLBACK_MIN_BUDGET_USD - 0.001
    )
    text = ai.start_lesson(session)
    assert "temporarily unavailable" in text.lower()
    assert client.chat.completions.create.call_count == 1


def test_tutor_primary_luna_continues_past_session_spend_cap(monkeypatch):
    """DEF-07: Tutor primary luna continues when spend >= $0.05."""
    from tutor.tutor_ai import TutorAI, SESSION_COST_LIMIT_USD
    from tutor.models import StudySession

    client = _client_returning(
        "Let's continue.\n\n**Check:** What is one step?",
        prompt_tokens=40,
        completion_tokens=20,
    )
    ai = TutorAI()
    ai.is_demo = False
    ai.client = client
    session = StudySession(user_id="t1", topic="Algebra", level="Beginner")
    ai._session_spend_usd[session.id] = SESSION_COST_LIMIT_USD + 0.01
    text = ai.start_lesson(session)
    assert "temporarily unavailable" not in text.lower()
    assert client.chat.completions.create.call_count == 1
    assert client.chat.completions.create.call_args.kwargs["model"] == "gpt-6-luna"
    assert ai._session_spent(session.id) > SESSION_COST_LIMIT_USD


def test_finance_answer_wires_session_cost_into_remaining(monkeypatch):
    """DEF-02: session_cost_usd must reduce remaining_budget passed to helper."""
    from finance.finance_ai import FinanceAI, SESSION_COST_LIMIT_USD
    from openai_helper import FALLBACK_MIN_BUDGET_USD
    import aihive_coach.openai_helper as helper

    monkeypatch.setattr("aihive_coach.config.config.OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_MODEL", "gpt-6-luna")
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_FALLBACK_MODEL", "gpt-6.1-terra")
    monkeypatch.setattr("aihive_coach.config.config._DEMO_FLAG", "false")

    seen = {}

    def _capture(*args, **kwargs):
        seen["remaining_budget_usd"] = kwargs.get("remaining_budget_usd")
        raise helper.ServiceUnavailableError(reason="forced")

    monkeypatch.setattr("finance.finance_ai.chat_completion", _capture)
    ai = FinanceAI()
    ai.is_demo = False
    ai.client = MagicMock()
    spent = SESSION_COST_LIMIT_USD - (FALLBACK_MIN_BUDGET_USD - 0.001)
    answer, cost = ai.answer(
        "How do I track grocery spending?",
        session_cost_usd=spent,
    )
    assert "temporarily unavailable" in answer.lower()
    assert seen["remaining_budget_usd"] == pytest.approx(
        SESSION_COST_LIMIT_USD - spent
    )
    assert seen["remaining_budget_usd"] < FALLBACK_MIN_BUDGET_USD


def test_config_load_reuses_flat_module(monkeypatch):
    """DEF-03: helper prefers already-imported flat config module object."""
    import sys
    import config as flat_config
    from openai_helper import _load_config

    # Ensure flat config is the one already loaded
    sys.modules["config"] = flat_config
    loaded = _load_config()
    assert loaded is flat_config.config


def test_developer_ai_helper_and_no_demo_on_failure(monkeypatch):
    from developer.developer_ai import DeveloperAI

    monkeypatch.setattr("aihive_coach.config.config.OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_MODEL", "gpt-6-luna")
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_FALLBACK_MODEL", "gpt-6.1-terra")
    monkeypatch.setattr("aihive_coach.config.config._DEMO_FLAG", "false")
    monkeypatch.setattr("aihive_coach.config.config.LOG_API_USAGE", True)

    client = _client_returning(
        '{"summary":"ok","issues":[]}',
        prompt_tokens=100,
        completion_tokens=20,
    )
    ai = DeveloperAI()
    ai.is_demo = False
    ai.client = client
    result = ai.review_code("print(1)", "python")
    assert result.is_demo is False
    assert "Demo mode" not in result.summary
    kwargs = client.chat.completions.create.call_args.kwargs
    assert "max_tokens" not in kwargs

    client.chat.completions.create.side_effect = Exception("fail")
    fail = ai.review_code("print(1)", "python")
    assert fail.is_demo is False
    assert "temporarily unavailable" in fail.summary.lower()
    assert "Demo mode" not in fail.summary


def test_finance_ai_helper_and_no_demo_on_failure(monkeypatch):
    from finance.finance_ai import FinanceAI

    monkeypatch.setattr("aihive_coach.config.config.OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_MODEL", "gpt-6-luna")
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_FALLBACK_MODEL", "gpt-6.1-terra")
    monkeypatch.setattr("aihive_coach.config.config._DEMO_FLAG", "false")

    client = _client_returning(
        "A budget starts with income minus planned expenses.",
        prompt_tokens=200,
        completion_tokens=80,
    )
    ai = FinanceAI()
    ai.is_demo = False
    ai.client = client
    answer, cost = ai.answer("How do I build a monthly budget?")
    assert "budget" in answer.lower()
    assert cost["cost_usd"] > 0
    assert cost["model"] == "gpt-6-luna"
    kwargs = client.chat.completions.create.call_args.kwargs
    assert "max_tokens" not in kwargs

    client.chat.completions.create.side_effect = Exception("fail")
    answer2, cost2 = ai.answer("How do I track expenses?")
    assert "temporarily unavailable" in answer2.lower()
    assert "Demo mode" not in answer2
    assert cost2["model"] == "unavailable"
