"""
QA-only risk probes for gpt-6-luna migration (offline, mocked).

These tests live on branch `qa/gpt6-luna-acceptance` only.
They are NOT part of the engineer PR. Run against a migration checkout:

  export GPT6_MIGRATION_ROOT=/path/to/chore/gpt6-luna-migration
  python3 -m pytest docs/qa/offline_probes/test_gpt6_risk_probes.py -q

Default: GPT6_MIGRATION_ROOT=/tmp/gpt6-migration (worktree used during review).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

ROOT = Path(os.environ.get("GPT6_MIGRATION_ROOT", "/tmp/gpt6-migration")).resolve()
if not (ROOT / "aihive_coach" / "openai_helper.py").exists():
    pytest.skip(
        f"Migration checkout not found at {ROOT}; set GPT6_MIGRATION_ROOT",
        allow_module_level=True,
    )

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "aihive_coach"))

from openai_helper import (  # noqa: E402
    ModelNotAllowedError,
    ServiceUnavailableError,
    chat_completion,
    validate_model,
)
from coach_ai import CoachAI  # noqa: E402
from models import CoachingSession  # noqa: E402
from config import config as coach_config  # noqa: E402


def _mock_response(content: str, prompt_tokens=10, completion_tokens=5):
    usage = SimpleNamespace(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
    )
    choice = SimpleNamespace(
        message=SimpleNamespace(content=content),
        finish_reason="stop",
    )
    return SimpleNamespace(choices=[choice], usage=usage)


def test_auth_401_does_not_fallback_or_call_terra():
    """R-07 / R-04: invalid auth must fail closed without model switch."""
    err = Exception("Incorrect API key provided")
    err.status_code = 401
    client = MagicMock()
    client.chat.completions.create.side_effect = err
    with pytest.raises(ServiceUnavailableError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            max_retries=0,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
            remaining_budget_usd=1.0,
        )
    assert client.chat.completions.create.call_count == 1
    assert client.chat.completions.create.call_args.kwargs["model"] == "gpt-6-luna"


def test_generic_500_does_not_fallback():
    """R-04: server errors must not switch to terra."""
    err = Exception("Internal server error")
    err.status_code = 500
    client = MagicMock()
    client.chat.completions.create.side_effect = err
    with pytest.raises(ServiceUnavailableError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            max_retries=0,
            primary_model="gpt-6-luna",
            fallback_model="gpt-6.1-terra",
            remaining_budget_usd=1.0,
        )
    assert client.chat.completions.create.call_count == 1


def test_config_env_model_override_fail_closed(monkeypatch):
    """M-07: OPENAI_MODEL=gpt-4o-mini must never reach create().

    Note: openai_helper prefers `aihive_coach.config` while coach_ai may use flat
    `config` — both must be patched (dual-import hazard documented in review).
    """
    import aihive_coach.config as pkg_config
    import config as flat_config

    for mod in (pkg_config, flat_config):
        monkeypatch.setattr(mod.config, "OPENAI_MODEL", "gpt-4o-mini")
        monkeypatch.setattr(mod.config, "OPENAI_FALLBACK_MODEL", "gpt-6.1-terra")
        monkeypatch.setattr(mod.Config, "OPENAI_MODEL", "gpt-4o-mini")
        monkeypatch.setattr(mod.Config, "OPENAI_FALLBACK_MODEL", "gpt-6.1-terra")

    client = MagicMock()
    with pytest.raises(ModelNotAllowedError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            primary_model=None,
            fallback_model=None,
        )
    client.chat.completions.create.assert_not_called()


def test_config_reuse_prefers_already_imported_flat_module(monkeypatch):
    """DEF-03 recheck @900c50b: helper _load_config prefers sys.modules['config']."""
    import config as flat_config

    monkeypatch.setattr(flat_config.config, "OPENAI_MODEL", "gpt-4o-mini")
    monkeypatch.setattr(flat_config.Config, "OPENAI_MODEL", "gpt-4o-mini")
    client = MagicMock()
    with pytest.raises(ModelNotAllowedError):
        chat_completion(
            client,
            [{"role": "user", "content": "hi"}],
            max_completion_tokens=50,
            primary_model=None,
            fallback_model=None,
        )
    client.chat.completions.create.assert_not_called()


def test_crisis_works_when_client_raises(monkeypatch):
    """C-03: crisis/1323 path independent of API health."""
    client = MagicMock()
    client.chat.completions.create.side_effect = Exception("api down")
    monkeypatch.setattr("coach_ai.db.save_session", lambda s: None)
    coach = CoachAI()
    coach.demo_mode = False
    coach.client = client
    session = CoachingSession(user_id="qa-crisis")
    response = asyncio.run(coach.get_response(session, "I want to end my life"))
    assert "1323" in response
    client.chat.completions.create.assert_not_called()


def test_demo_not_forced_when_key_set_auto(monkeypatch):
    """Risk: demo must not leak into production when key is set (ENABLE_DEMO_MODE=auto)."""
    monkeypatch.setattr("config.Config._DEMO_FLAG", "auto")
    monkeypatch.setattr("config.Config.OPENAI_API_KEY", "sk-test-fake-key")
    monkeypatch.setattr("config.config._DEMO_FLAG", "auto")
    monkeypatch.setattr("config.config.OPENAI_API_KEY", "sk-test-fake-key")
    assert coach_config.is_demo_mode() is False


def test_no_stream_flag_in_chat_kwargs():
    """Risk probe: non-streaming path only in helper kwargs."""
    from openai_helper import build_chat_kwargs

    kwargs = build_chat_kwargs(
        model="gpt-6-luna",
        messages=[{"role": "user", "content": "x"}],
        max_completion_tokens=32,
        temperature=0.5,
        reasoning_effort="none",
    )
    assert "stream" not in kwargs
    assert kwargs["model"] == "gpt-6-luna"


def test_coach_passes_remaining_budget_for_fallback_gate(monkeypatch):
    """DEF-01 recheck @900c50b: Coach must pass remaining_budget_usd into helper."""
    captured = {}

    def _capture(client, messages, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            content="What matters most about that?",
            model="gpt-6-luna",
            prompt_tokens=1,
            completion_tokens=1,
            total_tokens=2,
            estimated_cost_usd=0.001,
            estimated_cost_thb=0.034,
            fallback_reason=None,
            used_fallback=False,
        )

    monkeypatch.setattr("coach_ai.chat_completion", _capture)
    monkeypatch.setattr("coach_ai.db.save_session", lambda s: None)
    monkeypatch.setattr("coach_ai.db.log_api_usage", lambda log: None)
    coach = CoachAI()
    coach.demo_mode = False
    coach.client = MagicMock()
    session = CoachingSession(user_id="qa-budget")
    asyncio.run(coach.get_response(session, "I want clearer goals"))
    assert "remaining_budget_usd" in captured
    assert captured["remaining_budget_usd"] is not None


def test_helper_remaining_budget_gates_fallback_only_not_primary():
    """Inside chat_completion, low remaining still attempts primary luna."""
    from openai_helper import FALLBACK_MIN_BUDGET_USD

    client = MagicMock()
    client.chat.completions.create.return_value = _mock_response(
        "Primary still works", prompt_tokens=20, completion_tokens=10
    )
    result = chat_completion(
        client,
        [{"role": "user", "content": "hi"}],
        max_completion_tokens=50,
        max_retries=0,
        primary_model="gpt-6-luna",
        fallback_model="gpt-6.1-terra",
        remaining_budget_usd=FALLBACK_MIN_BUDGET_USD - 0.001,
    )
    assert result.model == "gpt-6-luna"
    assert client.chat.completions.create.call_count == 1


def test_coach_over_session_cap_blocks_primary_luna(monkeypatch):
    """
    CEO policy probe: main had no Coach $ session cap. @900c50b,
    _over_session_cap blocks PRIMARY replies once spend >= $0.05 — not terra-only.
    """
    from coach_ai import SESSION_COST_LIMIT_USD

    client = MagicMock()
    client.chat.completions.create.return_value = _mock_response("should not be called")
    monkeypatch.setattr("coach_ai.db.save_session", lambda s: None)
    coach = CoachAI()
    coach.demo_mode = False
    coach.client = client
    session = CoachingSession(user_id="qa-primary-cap")
    coach._session_spend_usd[session.id] = SESSION_COST_LIMIT_USD
    response = asyncio.run(coach.get_response(session, "อยากคุยต่ออีกสักข้อ"))
    assert "temporarily unavailable" in response.lower() or "ไม่พร้อมใช้งาน" in response
    client.chat.completions.create.assert_not_called()


def test_tutor_over_session_cap_blocks_primary(monkeypatch):
    from tutor.tutor_ai import TutorAI, SESSION_COST_LIMIT_USD
    from tutor.models import StudySession
    from openai_helper import SERVICE_UNAVAILABLE_MESSAGE

    ai = TutorAI()
    ai.is_demo = False
    ai.client = MagicMock()
    session = StudySession(user_id="qa-tutor-cap", topic="Algebra", level="Beginner")
    ai._session_spend_usd[session.id] = SESSION_COST_LIMIT_USD
    text = ai.start_lesson(session)
    assert text == SERVICE_UNAVAILABLE_MESSAGE
    ai.client.chat.completions.create.assert_not_called()


def test_allowlist_surface():
    validate_model("gpt-6-luna")
    with pytest.raises(ModelNotAllowedError):
        validate_model("gpt-4o")
