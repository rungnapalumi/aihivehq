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


def test_dual_config_import_paths_diverge_under_partial_patch(monkeypatch):
    """Risk probe: patching only flat config leaves helper on package defaults."""
    import aihive_coach.config as pkg_config
    import config as flat_config

    monkeypatch.setattr(flat_config.config, "OPENAI_MODEL", "gpt-4o-mini")
    monkeypatch.setattr(flat_config.Config, "OPENAI_MODEL", "gpt-4o-mini")
    # Package config left at allowlisted default — helper resolves via package path.
    client = MagicMock()
    client.chat.completions.create.return_value = _mock_response("ok")
    result = chat_completion(
        client,
        [{"role": "user", "content": "hi"}],
        max_completion_tokens=50,
        primary_model=None,
        fallback_model="gpt-6.1-terra",
    )
    # Demonstrates divergence: flat says mini, helper still used luna from package config
    assert flat_config.config.OPENAI_MODEL == "gpt-4o-mini"
    assert pkg_config.config.OPENAI_MODEL == "gpt-6-luna"
    assert result.model == "gpt-6-luna"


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


def test_coach_chat_omits_remaining_budget(monkeypatch):
    """
    Documents R-06 gap: Coach chat_completion calls do not pass remaining_budget_usd,
    so terra fallback is uncapped for Coach (and Tutor similarly).
    """
    captured = {}

    def _capture(client, messages, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            content="What matters most about that?",
            model="gpt-6-luna",
            prompt_tokens=1,
            completion_tokens=1,
            total_tokens=2,
            estimated_cost_usd=0.0,
            estimated_cost_thb=0.0,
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
    assert "remaining_budget_usd" not in captured


def test_allowlist_surface():
    validate_model("gpt-6-luna")
    with pytest.raises(ModelNotAllowedError):
        validate_model("gpt-4o")
