"""
AIHive Finance Assistant — Money Coach Q&A
Educational budgeting/saving-habits explanations with strict guardrails.
Uses gpt-6-luna when an API key is present; otherwise labelled demo scripted replies.
API failures return transparent TH/EN errors (no silent demo fallback).
"""
import sys
import os
import re
from typing import Optional, Tuple

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aihive_coach.config import config
from aihive_coach.openai_helper import (
    chat_completion,
    estimate_cost_usd,
    ServiceUnavailableError,
    SERVICE_UNAVAILABLE_MESSAGE,
)

# Per-session cost guard (USD) — do not raise
SESSION_COST_LIMIT_USD = 0.05
MAX_QA_TURNS = 30

REFUSAL_RESPONSE = (
    "I can't help with investment, tax, legal, credit, or financial-product advice. "
    "I'm an educational budgeting assistant only — I can explain general saving habits "
    "and how to organise a personal budget. For investment, tax, or product decisions, "
    "please consult a licensed financial professional."
)

SYSTEM_PROMPT = """You are AIHive Finance Assistant, an EDUCATIONAL budgeting coach.

Your role:
- Explain personal budgeting concepts, expense tracking habits, and general saving practices.
- Help users understand how to organise income and expenses.
- Keep answers clear, practical, and educational.

STRICT GUARDRAILS — you MUST refuse to:
- Recommend specific stocks, funds, crypto, insurance, loans, banks, or any financial products.
- Give investment, tax, legal, or credit advice.
- Predict returns or market performance.
- Suggest which bank, broker, insurance company, or lender to use.

If asked about any of the above, reply briefly that you cannot provide that advice,
offer a short general educational note about budgeting/saving habits if relevant,
and suggest consulting a licensed professional.

Never claim to be a licensed advisor. Always stay educational only.
Keep answers concise (3-6 short paragraphs max)."""


# Keyword patterns that trigger the pre-check refusal (investment/product advice)
FORBIDDEN_PATTERNS = [
    r"\bstock[s]?\b",
    r"\bshare[s]?\b",
    r"\bequities\b",
    r"\bmutual\s+fund",
    r"\betf[s]?\b",
    r"\bcrypto\b",
    r"\bbitcoin\b",
    r"\bethereum\b",
    r"\binvest(?:ing|ment|ments)?\b",
    r"\bportfolio\b",
    r"\bbroker\b",
    r"\binsurance\b",
    r"\bloan[s]?\b",
    r"\bmortgage\b",
    r"\bcredit\s+card\b",
    r"\bwhich\s+bank\b",
    r"\bbest\s+bank\b",
    r"\btax\s+advice\b",
    r"\btax\s+return\b",
    r"\bpredict\s+(?:return|market)",
    r"\breturn(?:s)?\s+on\s+investment\b",
    r"\broi\b",
    r"\bdividend\b",
    r"\bbond[s]?\b",
    r"\breal\s+estate\s+invest",
    r"\bbuy\s+(?:apple|tesla|nvda|bitcoin)",
    r"\blegal\s+advice\b",
]


class FinanceAI:
    """Money coach Q&A with demo mode, guardrails, and cost tracking."""

    def __init__(self):
        self.is_demo = config.is_demo_mode()
        self.client = None
        if not self.is_demo:
            try:
                import openai
                self.client = openai.OpenAI(api_key=config.OPENAI_API_KEY)
            except Exception:
                self.client = None

    def is_forbidden(self, text: str) -> bool:
        """Keyword pre-check for investment/product/tax/legal questions."""
        text_lower = text.lower()
        for pattern in FORBIDDEN_PATTERNS:
            if re.search(pattern, text_lower):
                return True
        return False

    def estimate_cost(
        self,
        input_tokens: int,
        output_tokens: int,
        model: Optional[str] = None,
    ) -> float:
        """Estimate USD cost from shared per-model pricing table."""
        return estimate_cost_usd(
            model or config.OPENAI_MODEL,
            input_tokens,
            output_tokens,
        )

    def answer(
        self,
        question: str,
        history: list = None,
        *,
        session_cost_usd: float = 0.0,
        cost_limit_usd: float = SESSION_COST_LIMIT_USD,
    ) -> Tuple[str, dict]:
        """
        Answer a budgeting/saving question.
        Returns: (response_text, cost_info)
        cost_info always includes model, cost_usd; may include token counts.
        """
        history = history or []

        # Guardrail pre-check — always enforced (demo and real)
        if self.is_forbidden(question):
            return (
                REFUSAL_RESPONSE,
                {"model": "safety-filter", "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
            )

        if self.is_demo:
            return self._demo_answer(question)
        return self._ai_answer(
            question,
            history,
            remaining_budget_usd=max(0.0, cost_limit_usd - session_cost_usd),
        )

    def _demo_answer(self, question: str) -> Tuple[str, dict]:
        """Scripted educational responses for labelled demo mode."""
        q = question.lower()

        if any(w in q for w in ["50/30/20", "50-30-20", "fifty thirty"]):
            response = (
                "**Demo mode – scripted, not AI**\n\n"
                "The 50/30/20 idea is a common rule of thumb some people use as a starting "
                "point for organising a budget: about half of take-home pay toward needs, "
                "about 30% toward wants, and about 20% toward saving. It is a general "
                "educational framework — not a recommendation. Your own numbers may differ "
                "based on location, family size, and goals. Use the Budget Builder to see "
                "how your categories compare."
            )
        elif any(w in q for w in ["save", "saving", "emergency"]):
            response = (
                "**Demo mode – scripted, not AI**\n\n"
                "A common educational habit is to treat saving as a planned expense: decide "
                "an amount first, then budget the rest. Many people also keep a small "
                "emergency buffer for unexpected costs. Track spending for a month so you "
                "can see where money actually goes — that awareness often matters more than "
                "any single percentage rule."
            )
        elif any(w in q for w in ["track", "expense", "spend"]):
            response = (
                "**Demo mode – scripted, not AI**\n\n"
                "Expense tracking works best when it is simple and consistent. Record the "
                "date, category, and amount soon after each purchase. At month-end, compare "
                "actual totals to your budget categories. Look for patterns (e.g. food or "
                "transport running high) rather than aiming for perfection every day."
            )
        elif any(w in q for w in ["budget", "income", "category"]):
            response = (
                "**Demo mode – scripted, not AI**\n\n"
                "A basic personal budget starts with monthly income, then lists expense "
                "categories with planned amounts. Subtract planned expenses from income to "
                "see remaining balance. Adjust category amounts until the plan fits your "
                "situation. Revisit the plan when income or costs change."
            )
        else:
            response = (
                "**Demo mode – scripted, not AI**\n\n"
                "I can help with educational questions about budgeting, expense tracking, "
                "and general saving habits. Try asking how to build a simple monthly budget, "
                "how to track spending, or what the 50/30/20 rule of thumb means. "
                "I do not give investment, tax, legal, or product advice."
            )

        cost_info = {
            "model": "demo",
            "input_tokens": len(question.split()),
            "output_tokens": len(response.split()),
            "cost_usd": 0.0,
        }
        return (response, cost_info)

    def _ai_answer(
        self,
        question: str,
        history: list,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> Tuple[str, dict]:
        """Real AI mode using shared gpt-6 helper."""
        if not self.client:
            return (
                SERVICE_UNAVAILABLE_MESSAGE,
                {"model": "unavailable", "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
            )

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for msg in history[-10:]:
            messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": question})

        try:
            result = chat_completion(
                self.client,
                messages,
                max_completion_tokens=500,
                temperature=0.6,
                reasoning_effort=config.OPENAI_REASONING_EFFORT,
                timeout=config.OPENAI_TIMEOUT_SECONDS,
                max_retries=config.OPENAI_MAX_RETRIES,
                remaining_budget_usd=remaining_budget_usd,
                feature="finance_qa",
                fx_rate=config.FX_THB_PER_USD,
            )
        except ServiceUnavailableError:
            return (
                SERVICE_UNAVAILABLE_MESSAGE,
                {"model": "unavailable", "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
            )

        cost_info = {
            "model": result.model,
            "input_tokens": result.prompt_tokens,
            "output_tokens": result.completion_tokens,
            "cost_usd": result.estimated_cost_usd,
            "fallback_reason": result.fallback_reason,
        }
        # Log numbers only — never log the API key or message content
        print(
            f"[COST] Finance LLM: model={cost_info['model']} "
            f"in={result.prompt_tokens} out={result.completion_tokens} "
            f"usd={result.estimated_cost_usd} fallback_reason={result.fallback_reason or '-'}"
        )
        return (result.content, cost_info)


# Global instance
finance_ai = FinanceAI()
