"""Offline tests: namespaced module result keys + Developer spend updates."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from aihive_coach.module_ui_state import (  # noqa: E402
    DEVELOPER_COST_KEY,
    DEVELOPER_RESULT_KEY,
    FINANCE_RESULT_KEY,
    HEADHUNTING_COST_KEY,
    HEADHUNTING_RESULT_KEY,
    apply_developer_spend,
    apply_headhunting_spend,
    get_module_result,
    isolate_active_module,
    set_module_result,
)


def test_developer_and_finance_result_keys_are_distinct():
    assert DEVELOPER_RESULT_KEY != FINANCE_RESULT_KEY
    assert DEVELOPER_RESULT_KEY != HEADHUNTING_RESULT_KEY
    assert FINANCE_RESULT_KEY != HEADHUNTING_RESULT_KEY
    assert DEVELOPER_RESULT_KEY.startswith("developer_")
    assert FINANCE_RESULT_KEY.startswith("finance_")
    assert HEADHUNTING_RESULT_KEY.startswith("headhunting_")


def test_isolate_active_module_clears_other_result():
    state = {
        DEVELOPER_RESULT_KEY: "**Likely cause:** null pointer",
        FINANCE_RESULT_KEY: "budget tip",
        HEADHUNTING_RESULT_KEY: "jd draft",
    }
    isolate_active_module(state, "finance")
    assert state[DEVELOPER_RESULT_KEY] is None
    assert state[HEADHUNTING_RESULT_KEY] is None
    assert state[FINANCE_RESULT_KEY] == "budget tip"

    state[DEVELOPER_RESULT_KEY] = "**Likely cause:** again"
    state[HEADHUNTING_RESULT_KEY] = "jd draft"
    isolate_active_module(state, "developer")
    assert state[FINANCE_RESULT_KEY] is None
    assert state[HEADHUNTING_RESULT_KEY] is None
    assert state[DEVELOPER_RESULT_KEY] == "**Likely cause:** again"

    state[FINANCE_RESULT_KEY] = "budget tip"
    state[HEADHUNTING_RESULT_KEY] = "jd draft"
    isolate_active_module(state, "headhunting")
    assert state[DEVELOPER_RESULT_KEY] is None
    assert state[FINANCE_RESULT_KEY] is None
    assert state[HEADHUNTING_RESULT_KEY] == "jd draft"


def test_set_get_module_result_namespaced():
    state = {}
    set_module_result(state, "developer", "**Likely cause:** boom")
    assert get_module_result(state, "developer") == "**Likely cause:** boom"
    assert get_module_result(state, "finance") is None
    assert FINANCE_RESULT_KEY not in state or state.get(FINANCE_RESULT_KEY) is None


def test_apply_developer_spend_updates_immediately():
    state = {DEVELOPER_COST_KEY: 0.0}
    total = apply_developer_spend(state, 0.001234)
    assert total == 0.001234
    assert state[DEVELOPER_COST_KEY] == 0.001234
    total2 = apply_developer_spend(state, 0.000001)
    assert abs(total2 - 0.001235) < 1e-9


def test_apply_headhunting_spend_updates_immediately():
    state = {HEADHUNTING_COST_KEY: 0.0}
    total = apply_headhunting_spend(state, 0.002)
    assert total == 0.002
    assert state[HEADHUNTING_COST_KEY] == 0.002
