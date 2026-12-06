from __future__ import annotations

from typing import Any

from app.models import CoachingMessage
from app.services.encryption import decrypt_text


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def empty_memory() -> dict[str, Any]:
    return {
        "stated_goal": None,
        "insights": [],
        "options": [],
        "customer_commitments": [],
        "turn_snippets": [],
    }


def update_memory_from_turn(memory: dict[str, Any], user_text: str | None, assistant_text: str | None) -> dict[str, Any]:
    mem = memory or empty_memory()
    if user_text and not mem.get("stated_goal") and len(user_text) > 8:
        mem["stated_goal"] = _clip(user_text, 400)
    if user_text:
        mem["turn_snippets"].append({"role": "user", "text": _clip(user_text, 280)})
    if assistant_text:
        mem["turn_snippets"].append({"role": "assistant", "text": _clip(assistant_text, 280)})
    if user_text and any(w in user_text.lower() for w in ("will ", "commit", "action", "ขั้นตอน", "จะทำ")):
        mem["customer_commitments"].append(_clip(user_text, 200))
    if assistant_text and "?" in assistant_text:
        mem["options"].append(_clip(assistant_text, 200))
    if user_text and len(user_text) > 30:
        mem["insights"].append(_clip(user_text, 160))
    mem["turn_snippets"] = mem["turn_snippets"][-40:]
    mem["insights"] = mem["insights"][-12:]
    mem["options"] = mem["options"][-12:]
    mem["customer_commitments"] = mem["customer_commitments"][-12:]
    return mem


def build_summary_context(memory: dict[str, Any], messages: list[CoachingMessage], goals: str = "") -> str:
    mem = memory or empty_memory()
    lines = [
        f"STATED_GOAL: {mem.get('stated_goal') or goals or 'unknown'}",
        "INSIGHTS: " + " | ".join(mem.get("insights") or [])[:2000],
        "OPTIONS: " + " | ".join(mem.get("options") or [])[:2000],
        "COMMITMENTS: " + " | ".join(mem.get("customer_commitments") or [])[:2000],
    ]
    for m in messages:
        ut = decrypt_text(m.user_text) if m.user_text else ""
        at = decrypt_text(m.assistant_text) if m.assistant_text else ""
        if ut:
            lines.append(f"user: {_clip(ut, 350)}")
        if at:
            lines.append(f"assistant: {_clip(at, 350)}")
    blob = "\n".join(lines)
    if len(blob) > 12000:
        head = "\n".join(lines[:6])
        tail = "\n".join(lines[-30:])
        blob = head + "\n...[middle turns compressed in structured memory]...\n" + tail
    return blob