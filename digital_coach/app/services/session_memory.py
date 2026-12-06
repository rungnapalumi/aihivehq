from __future__ import annotations

import re
from typing import Any

from app.config import settings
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
        "commitments": [],
        "corrections": [],
        "prior_explicit_risk": False,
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
        mem["prior_explicit_risk"] = status == "crisis_routed" or bool(mem.get("prior_explicit_risk"))
        return mem
    if user_text:
        if not mem.get("stated_goal") and len(user_text) > 12:
            mem["stated_goal"] = user_text[:2000]
        mem["turns"].append({"role": "user", "text": user_text})
        mem["facts"].append({"role": "user", "text": user_text})
        if _COMMIT_RE.search(user_text):
            mem["commitments"].append(user_text)
        if "not " in user_text.lower() or "actually" in user_text.lower() or "แก้" in user_text or "ไม่ใช่" in user_text:
            mem["corrections"].append(user_text)
    if assistant_text:
        mem["turns"].append({"role": "assistant", "text": assistant_text})
        mem["facts"].append({"role": "assistant", "text": assistant_text})
        if "?" in assistant_text:
            mem["options"].append(assistant_text)
    mem["turns"] = mem["turns"][-80:]
    mem["facts"] = mem["facts"][-120:]
    return mem


def _apply_budget(lines: list[str], cap: int) -> str:
    if cap <= 0:
        return ""
    blob = "\n".join(lines)
    if len(blob) <= cap:
        return blob
    head_n = min(8, len(lines))
    head = "\n".join(lines[:head_n])
    tail_lines = lines[head_n:]
    marker = "[structured memory retains middle turns; excerpts below are newest and goal anchors]"
    tail_budget = cap - len(head) - len(marker) - 2
    if tail_budget < 1:
        return blob[:cap]
    tail_parts: list[str] = []
    used = 0
    for line in reversed(tail_lines):
        extra = len(line) + (1 if tail_parts else 0)
        if used + extra > tail_budget:
            break
        tail_parts.insert(0, line)
        used += extra
    out = f"{head}\n{marker}\n" + "\n".join(tail_parts)
    return out[:cap]


def build_summary_context(
    memory: dict[str, Any], messages: list[CoachingMessage], goals: str = "", *, locale: str = "en"
) -> str:
    mem = memory or empty_memory()
    goal = mem.get("stated_goal") or goals or ""
    lines: list[str] = []
    if goal:
        lines.append(f"{_role_label(locale, 'user')}: {goal}")
    for correction in mem.get("corrections", []) or []:
        text = correction if isinstance(correction, str) else str(correction)
        lines.append(f"CORRECTION ({_role_label(locale, 'user')}): {text}")
    for commit in mem.get("commitments", []) or []:
        text = commit if isinstance(commit, str) else str(commit)
        lines.append(f"COMMITMENTS / ข้อตกลง / สิ่งที่จะทำ ({_role_label(locale, 'user')}): {text}")
    for m in sorted(messages, key=lambda x: x.created_at):
        if m.status in (MessageStatus.crisis_routed, MessageStatus.safety_check):
            continue
        ut = decrypt_text(m.user_text) if m.user_text else ""
        at = decrypt_text(m.assistant_text) if m.assistant_text else ""
        if ut:
            lines.append(f"{_role_label(locale, 'user')}: {ut}")
        if at:
            lines.append(f"{_role_label(locale, 'assistant')}: {at}")
    reserve = max(1, len(goals) + 1) if goals else 1
    cap = max(0, settings.summary_context_max_chars - reserve)
    return _apply_budget(lines, cap)