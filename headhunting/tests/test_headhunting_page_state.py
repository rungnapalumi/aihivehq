"""Offline tests for Head Hunting page session-state / single-result behaviour."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from aihive_coach.module_ui_state import (  # noqa: E402
    DEVELOPER_RESULT_KEY,
    HEADHUNTING_COST_KEY,
    HEADHUNTING_RESULT_KEY,
    apply_headhunting_spend,
    isolate_active_module,
    set_module_result,
)
from headhunting.headhunting_page import (  # noqa: E402
    _format_role_intake,
    STARTER_PROMPTS,
)
from headhunting.models import RoleIntakeResult  # noqa: E402


def test_role_intake_result_stored_only_under_headhunting_key():
    state = {DEVELOPER_RESULT_KEY: "should clear on isolate"}
    result = RoleIntakeResult(
        clarifying_questions=["What is success in 90 days?"],
        job_description="Draft JD",
        must_haves=["Ownership"],
        nice_to_haves=["SaaS"],
        estimated_cost_usd=0.002,
        is_demo=True,
    )
    md = _format_role_intake(result)
    assert "Job description" in md
    set_module_result(state, "headhunting", md)
    apply_headhunting_spend(state, result.estimated_cost_usd)

    assert state[HEADHUNTING_RESULT_KEY] == md
    assert state[HEADHUNTING_COST_KEY] == 0.002

    isolate_active_module(state, "developer")
    assert state[HEADHUNTING_RESULT_KEY] is None


def test_headhunting_page_has_single_latest_result_and_disclaimer():
    source = (ROOT / "headhunting" / "headhunting_page.py").read_text(encoding="utf-8")
    assert "def _record_success" in source
    assert "st.rerun()" in source
    assert source.count("## Latest result") == 1
    assert "AI assistant note" in source
    assert "licensed recruiter" in source.lower() or "not a licensed" in source.lower()
    assert "testimonials" in source.lower()
    assert 'key="nav_headhunting"' not in source  # nav lives in app.py


def test_starter_prompts_cover_all_workflows():
    assert set(STARTER_PROMPTS) == {
        "role_intake",
        "sourcing",
        "screening",
        "scorecard",
    }
    for text in STARTER_PROMPTS.values():
        assert len(text) > 20


def test_app_router_and_nav_include_head_hunting():
    app = (ROOT / "aihive_coach" / "app.py").read_text(encoding="utf-8")
    assert 'navigation = "Head Hunting"' in app
    assert 'page == "Head Hunting"' in app
    assert "show_headhunting_page" in app
    assert "nav_headhunting" in app
