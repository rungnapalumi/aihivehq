"""
Unit tests for HeadHuntingAI — all four features, demo labeling, cost guard,
mocked OpenAI (fake key via monkeypatch; never skip for missing real key).
"""
import sys
import os
import pytest
from unittest.mock import MagicMock

sys.path.append(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

from headhunting.headhunting_ai import (
    HeadHuntingAI,
    CostGuardExceeded,
    DEMO_LABEL,
    DEFAULT_SESSION_COST_LIMIT_USD,
)
from headhunting.models import (
    RoleIntakeResult,
    SourcingResult,
    ScreeningResult,
    ScorecardResult,
)


def _make_ai_with_mock(monkeypatch, content: str, prompt_tokens=120, completion_tokens=80):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-fake-key-not-real")
    monkeypatch.setattr(
        "aihive_coach.config.Config.OPENAI_API_KEY", "sk-test-fake-key-not-real"
    )
    monkeypatch.setattr(
        "aihive_coach.config.config.OPENAI_API_KEY", "sk-test-fake-key-not-real"
    )

    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = content
    mock_response.usage = MagicMock()
    mock_response.usage.prompt_tokens = prompt_tokens
    mock_response.usage.completion_tokens = completion_tokens
    mock_response.usage.total_tokens = prompt_tokens + completion_tokens
    mock_client.chat.completions.create.return_value = mock_response

    mock_openai_mod = MagicMock()
    mock_openai_mod.OpenAI.return_value = mock_client
    monkeypatch.setitem(sys.modules, "openai", mock_openai_mod)

    ai = HeadHuntingAI()
    assert ai.is_demo is False, "Fake key must disable demo mode"
    assert ai.client is mock_client
    return ai, mock_client


def _make_demo_ai(monkeypatch):
    monkeypatch.setattr("aihive_coach.config.Config.OPENAI_API_KEY", None)
    monkeypatch.setattr("aihive_coach.config.config.OPENAI_API_KEY", None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    ai = HeadHuntingAI()
    assert ai.is_demo is True
    return ai


def test_role_intake_ai_mocked(monkeypatch):
    payload = """
    {
      "clarifying_questions": ["What is the 90-day outcome?"],
      "job_description": "Product Manager JD draft",
      "must_haves": ["Roadmap ownership"],
      "nice_to_haves": ["B2B SaaS background"]
    }
    """
    ai, client = _make_ai_with_mock(monkeypatch, payload)
    result = ai.draft_role_intake("Product Manager", "Bangkok hybrid team")

    assert isinstance(result, RoleIntakeResult)
    assert result.is_demo is False
    assert "Product Manager" in result.job_description or "JD" in result.job_description
    assert result.must_haves
    assert result.estimated_cost_usd > 0
    client.chat.completions.create.assert_called_once()
    # Language instruction + system + user
    call_kwargs = client.chat.completions.create.call_args
    messages = call_kwargs.kwargs.get("messages") or call_kwargs[1].get("messages")
    assert any("Language rule" in m.get("content", "") for m in messages)


def test_role_intake_demo_labelled(monkeypatch):
    ai = _make_demo_ai(monkeypatch)
    result = ai.draft_role_intake("Backend Engineer", "Python FastAPI")
    assert result.is_demo is True
    assert result.estimated_cost_usd == 0.0
    assert DEMO_LABEL in result.job_description
    assert "AI-powered" not in result.job_description.lower()
    assert "testimonial" not in result.job_description.lower()
    assert len(result.must_haves) >= 1


def test_sourcing_ai_mocked(monkeypatch):
    payload = """
    {
      "sourcing_channels": ["LinkedIn", "Referrals"],
      "boolean_strings": ["(Python AND FastAPI)"],
      "outreach_messages": ["Hi {Name}, open to a chat?"],
      "notes": "Personalise every note"
    }
    """
    ai, client = _make_ai_with_mock(monkeypatch, payload)
    result = ai.draft_sourcing("Backend Engineer", "SEA remote")
    assert isinstance(result, SourcingResult)
    assert result.is_demo is False
    assert "LinkedIn" in result.sourcing_channels
    assert result.boolean_strings
    assert result.outreach_messages
    assert result.estimated_cost_usd > 0
    client.chat.completions.create.assert_called_once()


def test_sourcing_demo_labelled(monkeypatch):
    ai = _make_demo_ai(monkeypatch)
    result = ai.draft_sourcing("Data Analyst", "Bangkok")
    assert result.is_demo is True
    assert DEMO_LABEL in result.notes or any(DEMO_LABEL in m for m in result.outreach_messages)
    assert "partnership" not in result.notes.lower()
    assert result.boolean_strings


def test_screening_ai_mocked(monkeypatch):
    payload = """
    {
      "screening_criteria": ["Impact evidence"],
      "interview_questions": ["Tell me about a campaign you owned"],
      "red_flags": ["Vague ownership"]
    }
    """
    ai, client = _make_ai_with_mock(monkeypatch, payload)
    result = ai.draft_screening("Marketing Manager", "Demand gen")
    assert isinstance(result, ScreeningResult)
    assert result.is_demo is False
    assert result.interview_questions
    assert result.estimated_cost_usd > 0


def test_screening_demo_labelled(monkeypatch):
    ai = _make_demo_ai(monkeypatch)
    result = ai.draft_screening("Marketing Manager", "Bilingual Thai/English")
    assert result.is_demo is True
    joined = " ".join(result.interview_questions)
    assert DEMO_LABEL in joined
    assert len(result.screening_criteria) >= 1


def test_scorecard_ai_mocked(monkeypatch):
    payload = """
    {
      "scorecard_dimensions": ["Craft", "Communication"],
      "rating_scale": "1-5 scale",
      "offer_tips": ["Confirm comp band first"],
      "closing_tips": ["Address concerns promptly"]
    }
    """
    ai, client = _make_ai_with_mock(monkeypatch, payload)
    result = ai.draft_scorecard("CS Lead", "Finalists")
    assert isinstance(result, ScorecardResult)
    assert result.is_demo is False
    assert "Craft" in result.scorecard_dimensions
    assert result.offer_tips
    assert result.estimated_cost_usd > 0


def test_scorecard_demo_no_fake_claims(monkeypatch):
    ai = _make_demo_ai(monkeypatch)
    result = ai.draft_scorecard("CS Lead", "Offer stage")
    assert result.is_demo is True
    assert DEMO_LABEL in result.rating_scale
    blob = " ".join(
        result.scorecard_dimensions
        + result.offer_tips
        + result.closing_tips
        + [result.rating_scale]
    ).lower()
    assert "testimonial" not in blob
    assert "certified" not in blob
    assert "10,000 users" not in blob
    assert "placement success" not in blob


def test_cost_guard_blocks_call(monkeypatch):
    ai = _make_demo_ai(monkeypatch)
    with pytest.raises(CostGuardExceeded):
        ai.draft_role_intake(
            "PM",
            "notes",
            session_cost_usd=DEFAULT_SESSION_COST_LIMIT_USD,
            cost_limit_usd=DEFAULT_SESSION_COST_LIMIT_USD,
        )


def test_demo_never_logs_api_key(monkeypatch, capsys):
    ai = _make_demo_ai(monkeypatch)
    ai.draft_role_intake("Engineer", "Python")
    captured = capsys.readouterr()
    assert "sk-" not in captured.out
    assert "OPENAI_API_KEY" not in captured.out


def test_system_prompt_honesty_in_base():
    from headhunting import headhunting_ai as mod
    assert "not a licensed recruiter" in mod.BASE_SYSTEM.lower() or "not a licensed" in mod.BASE_SYSTEM
    assert "testimonials" in mod.BASE_SYSTEM.lower()
