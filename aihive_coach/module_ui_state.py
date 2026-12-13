"""
Namespaced Streamlit session-state keys for module UI results.

Prevents cross-module "Latest result" leaks (e.g. Developer diagnosis
appearing on Finance). Pure helpers — safe to unit-test without Streamlit.
"""
from __future__ import annotations

from typing import MutableMapping, Optional

# Per-module result markdown keys (never share a bare "last_result_md").
DEVELOPER_RESULT_KEY = "developer_last_result_md"
FINANCE_RESULT_KEY = "finance_last_result_md"
HEADHUNTING_RESULT_KEY = "headhunting_last_result_md"

DEVELOPER_COST_KEY = "developer_session_cost_usd"
FINANCE_COST_KEY = "finance_total_cost"
HEADHUNTING_COST_KEY = "headhunting_session_cost_usd"

MODULE_RESULT_KEYS = {
    "developer": DEVELOPER_RESULT_KEY,
    "finance": FINANCE_RESULT_KEY,
    "headhunting": HEADHUNTING_RESULT_KEY,
}


def result_key_for(module: str) -> str:
    try:
        return MODULE_RESULT_KEYS[module]
    except KeyError as exc:
        raise ValueError(f"unknown module: {module!r}") from exc


def get_module_result(state: MutableMapping, module: str) -> Optional[str]:
    return state.get(result_key_for(module))


def set_module_result(state: MutableMapping, module: str, markdown: Optional[str]) -> None:
    state[result_key_for(module)] = markdown


def clear_module_result(state: MutableMapping, module: str) -> None:
    state[result_key_for(module)] = None


def isolate_active_module(state: MutableMapping, active_module: str) -> None:
    """
    Clear result markdown for every module except the active one.

    Call when entering a module page so a prior module's "Latest result"
    cannot be read or shown by accident.
    """
    if active_module not in MODULE_RESULT_KEYS:
        raise ValueError(f"unknown module: {active_module!r}")
    for name, key in MODULE_RESULT_KEYS.items():
        if name != active_module:
            state[key] = None


def apply_developer_spend(state: MutableMapping, cost_usd: float) -> float:
    """Add estimated spend and return the new total (session-namespaced)."""
    current = float(state.get(DEVELOPER_COST_KEY, 0.0) or 0.0)
    updated = current + float(cost_usd or 0.0)
    state[DEVELOPER_COST_KEY] = updated
    return updated


def apply_headhunting_spend(state: MutableMapping, cost_usd: float) -> float:
    """Add estimated Head Hunting spend and return the new total."""
    current = float(state.get(HEADHUNTING_COST_KEY, 0.0) or 0.0)
    updated = current + float(cost_usd or 0.0)
    state[HEADHUNTING_COST_KEY] = updated
    return updated
