from __future__ import annotations

import copy
from typing import Any

from app.services.encryption import decrypt_text, encrypt_text
from app.services.session_memory import empty_memory


def _encrypt_field(value: str | None) -> str | None:
    if not value:
        return value
    return encrypt_text(value)


def _decrypt_field(value: str | None) -> str | None:
    if not value:
        return value
    return decrypt_text(value)


def load_session_memory(raw: dict | None) -> dict[str, Any]:
    if not raw:
        return empty_memory()
    if isinstance(raw, dict) and "_encrypted" in raw and len(raw) == 1:
        plain = _decrypt_field(raw.get("_encrypted"))
        if not plain:
            return empty_memory()
        import json

        try:
            data = json.loads(plain)
            return data if isinstance(data, dict) else empty_memory()
        except json.JSONDecodeError:
            return empty_memory()
    if not isinstance(raw, dict):
        return empty_memory()
    mem = copy.deepcopy(raw)
    if mem.get("stated_goal") and isinstance(mem["stated_goal"], str) and mem["stated_goal"].startswith("gAAAA"):
        mem["stated_goal"] = _decrypt_field(mem.get("stated_goal"))
    for key in ("commitments", "corrections", "decisions", "actions", "options", "insights"):
        items = mem.get(key) or []
        mem[key] = [_decrypt_field(x) if isinstance(x, str) else x for x in items]
    turns = []
    for t in mem.get("turns") or []:
        if isinstance(t, dict):
            turns.append({**t, "text": _decrypt_field(t.get("text"))})
        else:
            turns.append(t)
    mem["turns"] = turns
    facts = []
    for f in mem.get("facts") or []:
        if isinstance(f, dict):
            facts.append({**f, "text": _decrypt_field(f.get("text"))})
        else:
            facts.append(_decrypt_field(f) if isinstance(f, str) else f)
    mem["facts"] = facts
    return mem


def dump_session_memory(mem: dict[str, Any]) -> dict[str, Any]:
    """Persist structured memory; encrypt turn/fact text at rest (goal anchor stays readable)."""
    out = copy.deepcopy(mem)
    # Stated goal kept readable for summary anchors; detailed turns/facts encrypted at rest.
    out["stated_goal"] = mem.get("stated_goal")
    for key in ("commitments", "corrections", "decisions", "actions", "options", "insights"):
        items = out.get(key) or []
        out[key] = [_encrypt_field(x) if isinstance(x, str) else x for x in items]
    turns = []
    for t in out.get("turns") or []:
        if isinstance(t, dict):
            turns.append({**t, "text": _encrypt_field(t.get("text"))})
        else:
            turns.append(t)
    out["turns"] = turns
    facts = []
    for f in out.get("facts") or []:
        if isinstance(f, dict):
            facts.append({**f, "text": _encrypt_field(f.get("text"))})
        else:
            facts.append(_encrypt_field(f) if isinstance(f, str) else f)
    out["facts"] = facts
    return out


def memory_risk_hold(mem: dict) -> bool:
    return bool(mem.get("risk_hold_active"))


def update_risk_hold(mem: dict, *, crisis: bool, safety: bool, cleared: bool) -> dict:
    m = dict(mem)
    if cleared:
        m["risk_hold_active"] = False
        m["prior_explicit_risk"] = False
    elif crisis:
        m["risk_hold_active"] = True
        m["prior_explicit_risk"] = True
    elif safety:
        m["risk_hold_active"] = True
    return m