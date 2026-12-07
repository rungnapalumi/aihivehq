#!/usr/bin/env python3
"""
Live validation script for gpt-6-luna / gpt-6.1-terra migration.

NOT run in CI / by agents. For staged human validation only.

Hard spend controls:
  - Fixed synthetic prompt list
  - Max request count
  - max_completion_tokens cap
  - Retry limit
  - Running cost tally stops before configurable THB ceiling (default 150 THB, FX 34.0)

Reads OPENAI_API_KEY from the environment only. Never prints the key or message bodies
beyond a short prompt id label.

Usage:
  export OPENAI_API_KEY=...
  python scripts/live_validate_gpt6.py
  python scripts/live_validate_gpt6.py --max-thb 50 --max-requests 4
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "aihive_coach"))

from openai_helper import (  # noqa: E402
    DEFAULT_FX_THB_PER_USD,
    chat_completion,
    estimate_cost_thb,
)


SYNTHETIC_PROMPTS = [
    ("en_coach", "I want to improve how I give feedback at work. Ask one clarifying question."),
    ("th_coach", "อยากวางแผนเป้าหมายการทำงานให้ชัดขึ้น ช่วยถามคำถามสั้น ๆ หนึ่งข้อ"),
    ("tutor", "Explain photosynthesis in two short sentences for a beginner, then ask one check question."),
    ("finance", "Explain the 50/30/20 budgeting rule of thumb in three sentences. Educational only."),
    ("developer", "List two common Python KeyError debugging steps in one short paragraph."),
]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Live gpt-6 validation with hard spend controls")
    p.add_argument("--max-thb", type=float, default=150.0, help="Stop before this THB spend ceiling")
    p.add_argument("--fx", type=float, default=DEFAULT_FX_THB_PER_USD, help="THB per USD")
    p.add_argument("--max-requests", type=int, default=len(SYNTHETIC_PROMPTS))
    p.add_argument("--max-completion-tokens", type=int, default=120)
    p.add_argument("--max-retries", type=int, default=1)
    p.add_argument("--primary", default=os.getenv("OPENAI_MODEL", "gpt-6-luna"))
    p.add_argument("--fallback", default=os.getenv("OPENAI_FALLBACK_MODEL", "gpt-6.1-terra"))
    p.add_argument("--timeout", type=float, default=30.0)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("ERROR: OPENAI_API_KEY is not set (read from env only).")
        return 2

    from openai import OpenAI

    client = OpenAI(api_key=api_key)
    running_usd = 0.0
    running_thb = 0.0
    completed = 0

    print("=== Live gpt-6 validation ===")
    print(f"primary={args.primary} fallback={args.fallback}")
    print(
        f"limits: max_requests={args.max_requests} "
        f"max_completion_tokens={args.max_completion_tokens} "
        f"max_retries={args.max_retries} max_thb={args.max_thb} fx={args.fx}"
    )
    print("(prompt text and API key are not printed)")

    for prompt_id, prompt_text in SYNTHETIC_PROMPTS[: args.max_requests]:
        # Pre-check ceiling using a conservative terra-sized estimate so we stop before overspend
        projected = estimate_cost_thb(
            args.fallback,
            800,
            args.max_completion_tokens,
            fx_rate=args.fx,
        )
        if running_thb + projected > args.max_thb:
            print(
                f"STOP before request prompt_id={prompt_id}: "
                f"running_thb={running_thb:.4f} + projected={projected:.4f} > ceiling={args.max_thb}"
            )
            break

        try:
            result = chat_completion(
                client,
                [
                    {
                        "role": "system",
                        "content": "Reply briefly. Synthetic validation only.",
                    },
                    {"role": "user", "content": prompt_text},
                ],
                max_completion_tokens=args.max_completion_tokens,
                temperature=0.3,
                reasoning_effort="none",
                timeout=args.timeout,
                max_retries=args.max_retries,
                primary_model=args.primary,
                fallback_model=args.fallback,
                remaining_budget_usd=max(0.0, (args.max_thb - running_thb) / args.fx),
                feature=f"live_validate:{prompt_id}",
                fx_rate=args.fx,
            )
        except Exception as exc:  # noqa: BLE001
            print(
                f"FAIL prompt_id={prompt_id} error_type={type(exc).__name__} "
                f"(no content logged)"
            )
            return 1

        running_usd += result.estimated_cost_usd
        running_thb += result.estimated_cost_thb
        completed += 1
        print(
            f"OK prompt_id={prompt_id} model={result.model} "
            f"prompt_tokens={result.prompt_tokens} completion_tokens={result.completion_tokens} "
            f"cost_usd={result.estimated_cost_usd:.8f} cost_thb={result.estimated_cost_thb:.6f} "
            f"fallback_reason={result.fallback_reason or '-'} "
            f"running_thb={running_thb:.4f}"
        )

        if running_thb >= args.max_thb:
            print(f"STOP: running_thb={running_thb:.4f} reached ceiling={args.max_thb}")
            break

    print(
        f"DONE completed={completed} total_usd={running_usd:.8f} total_thb={running_thb:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
