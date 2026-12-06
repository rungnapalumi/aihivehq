from __future__ import annotations

import re
from typing import Any

from app.config import get_settings
from app.models import CoachingMessage, MessageStatus
from app.services.encryption import decrypt_text

_COMMIT_RE = re.compile(r"\b(i commit|i'll commit|i will commit|สิ่งที่จะทำ|ข้อตกลง)\b", re.I)


def empty_memory() -> dict[str, Any]:
    return {
        "stated_goal": None,
        "facts": [],
        "insights": [],
        "options": [],
        "decisions": [],
        "actions": [],
        "commitments": [],
        "corrections": [],
        "prior_explicit_risk": False,
        "risk_hold_active": False,
        "turns": [],
    }


def _role_label(locale: str, role: str) -> str:
    if role == "user":
        return "customer" if not locale.startswith("th") else "ลูกค้า"
    return "coach" if not locale.startswith("th") else "โค้ช"


def update_memory_from_turn(
    memory: dict[str, Any],
    user_text: str | None,
    assistant_text: str | None,
    *,
    locale: str = "en",
    status: str | None = None,
) -> dict[str, Any]:
    mem = dict(memory or empty_memory())
    if status in ("crisis_routed", "safety_check"):
        return mem
    if user_text:
        if not mem.get("stated_goal") and len(user_text) > 12:
            mem["stated_goal"] = user_text[:2000]
        mem["turns"].append({"role": "user", "text": user_text})
        mem["facts"].append({"role": "user", "text": user_text, "kind": "fact"})
        if _COMMIT_RE.search(user_text):
            mem["commitments"].append(user_text)
        if "not " in user_text.lower() or "actually" in user_text.lower() or "แก้" in user_text or "ไม่ใช่" in user_text:
            mem["corrections"].append(user_text)
    if assistant_text:
        mem["turns"].append({"role": "assistant", "text": assistant_text})
        mem["facts"].append({"role": "assistant", "text": assistant_text, "kind": "fact"})
        if "?" in assistant_text:
            mem["options"].append(assistant_text)
        if any(w in assistant_text.lower() for w in ("decide", "decision", "ตัดสินใจ")):
            mem["decisions"].append(assistant_text)
        if any(w in assistant_text.lower() for w in ("action", "next step", "ลงมือ")):
            mem["actions"].append(assistant_text)
    mem["turns"] = mem["turns"][-80:]
    mem["facts"] = mem["facts"][-120:]
    return mem


def _truncate_line(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max(0, max_len - 3)] + "..."


def _apply_budget(structured: list[str], verbatim: list[str], cap: int) -> str:
    parts = [ln for ln in structured if ln]
    used = sum(len(p) + 1 for p in parts)
    if used >= cap:
        out = []
        for ln in parts:
            if not out:
                out.append(_truncate_line(ln, cap))
                break
            if sum(len(x) + 1 for x in out) + len(ln) + 1 <= cap:
                out.append(ln)
            else:
                out.append(_truncate_line(ln, cap - sum(len(x) + 1 for x in out)))
                break
        return "\n".join(out)[:cap]
    remain = cap - used
    for ln in verbatim:
        extra = len(ln) + (1 if parts else 0)
        if extra <= remain:
            parts.append(ln)
            remain -= extra
        else:
            if remain > 20:
                parts.append(_truncate_line(ln, remain - 1))
            break
    return "\n".join(parts)[:cap]


def build_summary_context(
    memory: dict[str, Any], messages: list[CoachingMessage], goals: str = "", *, locale: str = "en"
) -> str:
    mem = memory or empty_memory()
    goal = mem.get("stated_goal") or goals or ""
    structured: list[str] = []
    if goal:
        structured.append(f"GOAL ({_role_label(locale, 'user')}): {goal}")
    for correction in mem.get("corrections", []) or []:
        text = correction if isinstance(correction, str) else str(correction)
        structured.append(f"CORRECTION ({_role_label(locale, 'user')}): {text}")
    for commit in mem.get("commitments", []) or []:
        text = commit if isinstance(commit, str) else str(commit)
        structured.append(f"COMMITMENT ({_role_label(locale, 'user')}): {text}")
    for item in mem.get("decisions", []) or []:
        structured.append(f"DECISION: {item if isinstance(item, str) else str(item)}")
    for item in mem.get("actions", []) or []:
        structured.append(f"ACTION: {item if isinstance(item, str) else str(item)}")
    for fact in mem.get("facts", []) or []:
        if isinstance(fact, dict):
            text = fact.get("text") or ""
            role = fact.get("role") or "user"
            structured.append(f"FACT ({_role_label(locale, role)}): {text}")
        elif isinstance(fact, str):
            structured.append(f"FACT: {fact}")

    for t in mem.get("turns") or []:
        if isinstance(t, dict) and t.get("text"):
            role = t.get("role") or "user"
            structured.append(f"TURN ({_role_label(locale, role)}): {t['text']}")

    verbatim: list[str] = []
    for m in sorted(messages, key=lambda x: x.created_at):
        if m.status in (MessageStatus.crisis_routed, MessageStatus.safety_check):
            continue
        ut = decrypt_text(m.user_text) if m.user_text else ""
        at = decrypt_text(m.assistant_text) if m.assistant_text else ""
        if ut:
            verbatim.append(f"{_role_label(locale, 'user')}: {ut}")
        if at:
            verbatim.append(f"{_role_label(locale, 'assistant')}: {at}")

    reserve = max(1, len(goals) + 1) if goals else 1
    cap = max(0, get_settings().summary_context_max_chars - reserve)
    return _apply_budget(structured, verbatim, cap)