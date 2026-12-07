"""Offline tests for Developer page session-state / single-result behaviour."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from aihive_coach.module_ui_state import (  # noqa: E402
    DEVELOPER_COST_KEY,
    DEVELOPER_RESULT_KEY,
    FINANCE_RESULT_KEY,
    apply_developer_spend,
    isolate_active_module,
    set_module_result,
)
from developer.developer_page import _format_debug  # noqa: E402
from developer.models import DebugResult  # noqa: E402


def test_debug_result_stored_only_under_developer_key():
    state = {FINANCE_RESULT_KEY: "should stay until isolate"}
    result = DebugResult(
        likely_cause="missing import",
        verification_steps=["run pytest"],
        suggested_fix="add import",
        estimated_cost_usd=0.002,
        is_demo=True,
    )
    md = _format_debug(result)
    assert "Likely cause" in md
    set_module_result(state, "developer", md)
    apply_developer_spend(state, result.estimated_cost_usd)

    assert state[DEVELOPER_RESULT_KEY] == md
    assert "Likely cause" in state[DEVELOPER_RESULT_KEY]
    assert state[DEVELOPER_COST_KEY] == 0.002

    # Entering Finance clears Developer result (no cross-module Latest result)
    isolate_active_module(state, "finance")
    assert state[DEVELOPER_RESULT_KEY] is None


def test_developer_page_handlers_do_not_inline_duplicate_markdown():
    """Guards against regressing to st.markdown(md) inside submit handlers + Latest result."""
    source = (ROOT / "developer" / "developer_page.py").read_text(encoding="utf-8")
    # Success path must rerun after recording; result rendered once from session state.
    assert "def _record_success" in source
    assert "st.rerun()" in source
    # Exactly one "## Latest result" heading in the page module
    assert source.count("## Latest result") == 1
    # No leftover un-namespaced debug widget key
    assert 'key="debug_lang"' not in source
    assert 'key="developer_debug_lang"' in source
