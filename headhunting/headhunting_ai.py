"""
AIHive Head Hunting Agent — AI logic
Real OpenAI (gpt-6-luna / gpt-6.1-terra) when a key is present; scripted demo otherwise.
Includes per-call estimated cost logging (numbers only) and helpers for a
per-session cost guard. API failures return transparent errors (no silent demo).
Replies follow the user's language (Thai or English).
"""
import json
import logging
import re
import sys
import os
from typing import Optional, Tuple, List

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aihive_coach.config import config
from aihive_coach.language_match import reply_language_instruction
from aihive_coach.openai_helper import (
    chat_completion,
    estimate_cost_usd,
    ServiceUnavailableError,
    SERVICE_UNAVAILABLE_MESSAGE,
)
from headhunting.models import (
    RoleIntakeResult,
    SourcingResult,
    ScreeningResult,
    ScorecardResult,
)

DEFAULT_SESSION_COST_LIMIT_USD = 0.05

logger = logging.getLogger("headhunting_ai")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


DEMO_LABEL = "Demo mode – scripted, not AI"

BASE_SYSTEM = (
    "You are AIHive Head Hunting, a practical talent-acquisition assistant. "
    "Help with role intake, job descriptions, sourcing strategy, Boolean search "
    "strings, outreach drafts, screening criteria, interview questions, "
    "evaluation scorecards, and offer/closing tips. "
    "Be clear and honest: you are an AI assistant, not a licensed recruiter or "
    "employment lawyer. Do not invent customer testimonials, user counts, "
    "partnerships, certifications, or placement success rates. "
    "Do not claim access to live candidate databases or guarantee hires. "
    "Keep advice practical and actionable."
)


class CostGuardExceeded(Exception):
    """Raised when a session would exceed its estimated cost limit."""

    def __init__(self, session_cost: float, limit: float):
        self.session_cost = session_cost
        self.limit = limit
        super().__init__(
            f"Session cost guard exceeded: {session_cost:.6f} >= {limit:.6f}"
        )


class HeadHuntingAI:
    """Talent acquisition workflows with demo mode and cost tracking."""

    def __init__(self):
        self.is_demo = config.is_demo_mode()
        self.client = None
        if not self.is_demo:
            try:
                import openai
                self.client = openai.OpenAI(api_key=config.OPENAI_API_KEY)
            except Exception:
                self.client = None

    @staticmethod
    def estimate_cost(
        prompt_tokens: int,
        completion_tokens: int,
        model: Optional[str] = None,
    ) -> float:
        return estimate_cost_usd(
            model or config.OPENAI_MODEL,
            prompt_tokens,
            completion_tokens,
        )

    @staticmethod
    def log_estimated_cost(
        prompt_tokens: int,
        completion_tokens: int,
        estimated_cost_usd: float,
        feature: str,
        model: Optional[str] = None,
        fallback_reason: Optional[str] = None,
    ) -> None:
        if not config.LOG_API_USAGE:
            return
        logger.info(
            "headhunting_cost feature=%s model=%s prompt_tokens=%d "
            "completion_tokens=%d estimated_cost_usd=%.8f fallback_reason=%s",
            feature,
            model or config.OPENAI_MODEL,
            prompt_tokens,
            completion_tokens,
            estimated_cost_usd,
            fallback_reason or "-",
        )

    @staticmethod
    def check_cost_guard(
        session_cost_usd: float,
        limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> None:
        if session_cost_usd >= limit_usd:
            raise CostGuardExceeded(session_cost_usd, limit_usd)

    # ------------------------------------------------------------------
    # Public feature APIs
    # ------------------------------------------------------------------
    def draft_role_intake(
        self,
        role_title: str,
        details: str,
        session_cost_usd: float = 0.0,
        cost_limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> RoleIntakeResult:
        self.check_cost_guard(session_cost_usd, cost_limit_usd)
        if self.is_demo:
            return self._demo_role_intake(role_title, details)
        if not self.client:
            return self._unavailable_role_intake()
        remaining = max(0.0, cost_limit_usd - session_cost_usd)
        return self._ai_role_intake(
            role_title, details, remaining_budget_usd=remaining
        )

    def draft_sourcing(
        self,
        role_title: str,
        details: str,
        session_cost_usd: float = 0.0,
        cost_limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> SourcingResult:
        self.check_cost_guard(session_cost_usd, cost_limit_usd)
        if self.is_demo:
            return self._demo_sourcing(role_title, details)
        if not self.client:
            return self._unavailable_sourcing()
        remaining = max(0.0, cost_limit_usd - session_cost_usd)
        return self._ai_sourcing(
            role_title, details, remaining_budget_usd=remaining
        )

    def draft_screening(
        self,
        role_title: str,
        details: str,
        session_cost_usd: float = 0.0,
        cost_limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> ScreeningResult:
        self.check_cost_guard(session_cost_usd, cost_limit_usd)
        if self.is_demo:
            return self._demo_screening(role_title, details)
        if not self.client:
            return self._unavailable_screening()
        remaining = max(0.0, cost_limit_usd - session_cost_usd)
        return self._ai_screening(
            role_title, details, remaining_budget_usd=remaining
        )

    def draft_scorecard(
        self,
        role_title: str,
        details: str,
        session_cost_usd: float = 0.0,
        cost_limit_usd: float = DEFAULT_SESSION_COST_LIMIT_USD,
    ) -> ScorecardResult:
        self.check_cost_guard(session_cost_usd, cost_limit_usd)
        if self.is_demo:
            return self._demo_scorecard(role_title, details)
        if not self.client:
            return self._unavailable_scorecard()
        remaining = max(0.0, cost_limit_usd - session_cost_usd)
        return self._ai_scorecard(
            role_title, details, remaining_budget_usd=remaining
        )

    # ------------------------------------------------------------------
    # OpenAI calls
    # ------------------------------------------------------------------
    def _chat(
        self,
        system: str,
        user: str,
        feature: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> Tuple[str, float]:
        if not self.client:
            raise ServiceUnavailableError(reason="openai_client_missing")
        lang = reply_language_instruction(user)
        result = chat_completion(
            self.client,
            [
                {"role": "system", "content": system},
                {"role": "system", "content": lang},
                {"role": "user", "content": user},
            ],
            max_completion_tokens=min(config.MAX_TOKENS, 1500),
            temperature=0.4,
            reasoning_effort=config.OPENAI_REASONING_EFFORT,
            timeout=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
            remaining_budget_usd=remaining_budget_usd,
            feature=feature,
            fx_rate=config.FX_THB_PER_USD,
        )
        self.log_estimated_cost(
            result.prompt_tokens,
            result.completion_tokens,
            result.estimated_cost_usd,
            feature,
            model=result.model,
            fallback_reason=result.fallback_reason,
        )
        return result.content, result.estimated_cost_usd

    def _unavailable_role_intake(self) -> RoleIntakeResult:
        return RoleIntakeResult(
            clarifying_questions=[],
            job_description=SERVICE_UNAVAILABLE_MESSAGE,
            must_haves=[],
            nice_to_haves=[],
            is_demo=False,
            estimated_cost_usd=0.0,
        )

    def _unavailable_sourcing(self) -> SourcingResult:
        return SourcingResult(
            sourcing_channels=[],
            boolean_strings=[],
            outreach_messages=[],
            notes=SERVICE_UNAVAILABLE_MESSAGE,
            is_demo=False,
            estimated_cost_usd=0.0,
        )

    def _unavailable_screening(self) -> ScreeningResult:
        return ScreeningResult(
            screening_criteria=[],
            interview_questions=[SERVICE_UNAVAILABLE_MESSAGE],
            red_flags=[],
            is_demo=False,
            estimated_cost_usd=0.0,
        )

    def _unavailable_scorecard(self) -> ScorecardResult:
        return ScorecardResult(
            scorecard_dimensions=[],
            rating_scale=SERVICE_UNAVAILABLE_MESSAGE,
            offer_tips=[],
            closing_tips=[],
            is_demo=False,
            estimated_cost_usd=0.0,
        )

    def _ai_role_intake(
        self,
        role_title: str,
        details: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> RoleIntakeResult:
        system = (
            f"{BASE_SYSTEM} Draft a practical job description and clarify gaps. "
            "Respond ONLY with valid JSON:\n"
            '{"clarifying_questions":["..."],"job_description":"...",'
            '"must_haves":["..."],"nice_to_haves":["..."]}'
        )
        user = f"Role title: {role_title}\n\nRole context / notes:\n{details}"
        try:
            text, cost = self._chat(
                system, user, "role_intake", remaining_budget_usd=remaining_budget_usd
            )
            data = self._parse_json(text)
            return RoleIntakeResult(
                clarifying_questions=_as_str_list(data.get("clarifying_questions")),
                job_description=str(data.get("job_description", text[:800])),
                must_haves=_as_str_list(data.get("must_haves")),
                nice_to_haves=_as_str_list(data.get("nice_to_haves")),
                is_demo=False,
                estimated_cost_usd=cost,
            )
        except ServiceUnavailableError:
            return self._unavailable_role_intake()
        except Exception:
            return self._unavailable_role_intake()

    def _ai_sourcing(
        self,
        role_title: str,
        details: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> SourcingResult:
        system = (
            f"{BASE_SYSTEM} Propose sourcing channels, Boolean search strings, "
            "and short outreach message drafts. Respond ONLY with valid JSON:\n"
            '{"sourcing_channels":["..."],"boolean_strings":["..."],'
            '"outreach_messages":["..."],"notes":"..."}'
        )
        user = f"Role title: {role_title}\n\nRole / market notes:\n{details}"
        try:
            text, cost = self._chat(
                system, user, "sourcing", remaining_budget_usd=remaining_budget_usd
            )
            data = self._parse_json(text)
            return SourcingResult(
                sourcing_channels=_as_str_list(data.get("sourcing_channels")),
                boolean_strings=_as_str_list(data.get("boolean_strings")),
                outreach_messages=_as_str_list(data.get("outreach_messages")),
                notes=str(data.get("notes", "")),
                is_demo=False,
                estimated_cost_usd=cost,
            )
        except ServiceUnavailableError:
            return self._unavailable_sourcing()
        except Exception:
            return self._unavailable_sourcing()

    def _ai_screening(
        self,
        role_title: str,
        details: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> ScreeningResult:
        system = (
            f"{BASE_SYSTEM} Build resume screening criteria and structured "
            "interview questions. Respond ONLY with valid JSON:\n"
            '{"screening_criteria":["..."],"interview_questions":["..."],'
            '"red_flags":["..."]}'
        )
        user = f"Role title: {role_title}\n\nRole / screening notes:\n{details}"
        try:
            text, cost = self._chat(
                system, user, "screening", remaining_budget_usd=remaining_budget_usd
            )
            data = self._parse_json(text)
            return ScreeningResult(
                screening_criteria=_as_str_list(data.get("screening_criteria")),
                interview_questions=_as_str_list(data.get("interview_questions")),
                red_flags=_as_str_list(data.get("red_flags")),
                is_demo=False,
                estimated_cost_usd=cost,
            )
        except ServiceUnavailableError:
            return self._unavailable_screening()
        except Exception:
            return self._unavailable_screening()

    def _ai_scorecard(
        self,
        role_title: str,
        details: str,
        *,
        remaining_budget_usd: Optional[float] = None,
    ) -> ScorecardResult:
        system = (
            f"{BASE_SYSTEM} Build an evaluation scorecard and practical "
            "offer/closing tips. Respond ONLY with valid JSON:\n"
            '{"scorecard_dimensions":["..."],"rating_scale":"...",'
            '"offer_tips":["..."],"closing_tips":["..."]}'
        )
        user = f"Role title: {role_title}\n\nEvaluation / offer notes:\n{details}"
        try:
            text, cost = self._chat(
                system, user, "scorecard", remaining_budget_usd=remaining_budget_usd
            )
            data = self._parse_json(text)
            return ScorecardResult(
                scorecard_dimensions=_as_str_list(data.get("scorecard_dimensions")),
                rating_scale=str(data.get("rating_scale", "")),
                offer_tips=_as_str_list(data.get("offer_tips")),
                closing_tips=_as_str_list(data.get("closing_tips")),
                is_demo=False,
                estimated_cost_usd=cost,
            )
        except ServiceUnavailableError:
            return self._unavailable_scorecard()
        except Exception:
            return self._unavailable_scorecard()

    @staticmethod
    def _parse_json(text: str) -> dict:
        text = text.strip()
        fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if fence:
            text = fence.group(1)
        else:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                text = text[start : end + 1]
        return json.loads(text)

    # ------------------------------------------------------------------
    # Demo (scripted) responses
    # ------------------------------------------------------------------
    def _demo_role_intake(self, role_title: str, details: str) -> RoleIntakeResult:
        title = (role_title or "Role").strip() or "Role"
        return RoleIntakeResult(
            clarifying_questions=[
                f"What are the top 3 outcomes this {title} must deliver in the first 90 days?",
                "Is the role remote, hybrid, or on-site — and in which location(s)?",
                "What is the approved compensation range and seniority level?",
            ],
            job_description=(
                f"**{DEMO_LABEL}**\n\n"
                f"## {title}\n\n"
                f"**About the role**\n"
                f"We are hiring a {title} to help deliver clear outcomes for the team. "
                f"This draft is a starting point — refine with hiring-manager input.\n\n"
                f"**Context notes:** {(details or 'Not provided').strip()[:400]}\n\n"
                f"**Responsibilities**\n"
                f"- Own day-to-day delivery for core {title} workstreams\n"
                f"- Collaborate with stakeholders and communicate progress clearly\n"
                f"- Improve processes and share knowledge with the team\n\n"
                f"**Requirements**\n"
                f"- Relevant experience for a {title}\n"
                f"- Strong communication and problem-solving skills\n"
                f"- Comfortable working with documented goals and feedback loops"
            ),
            must_haves=[
                f"Hands-on experience relevant to {title}",
                "Clear written and verbal communication",
                "Ability to prioritise and deliver against agreed goals",
            ],
            nice_to_haves=[
                "Experience mentoring or documenting processes",
                "Familiarity with the team's industry or tools",
            ],
            is_demo=True,
            estimated_cost_usd=0.0,
        )

    def _demo_sourcing(self, role_title: str, details: str) -> SourcingResult:
        title = (role_title or "Role").strip() or "Role"
        keyword = title.split()[0] if title else "role"
        return SourcingResult(
            sourcing_channels=[
                "Professional networks (LinkedIn / industry communities)",
                "Employee referrals and alumni networks",
                "Niche job boards or Slack/Discord communities for the craft",
                "University / bootcamp talent pools (if early-career)",
            ],
            boolean_strings=[
                f'("{title}" OR "{keyword}") AND (hiring OR open OR interested)',
                f'("{keyword}") AND (experience OR years) AND NOT (intern)',
            ],
            outreach_messages=[
                (
                    f"**{DEMO_LABEL}**\n\n"
                    f"Hi {{Name}}, I came across your background and thought you might "
                    f"be a fit for a {title} opportunity we're supporting. Would you be "
                    f"open to a short conversation about the role and what you're looking for?"
                ),
                (
                    f"Hello {{Name}} — we're hiring a {title}. Your experience stood out. "
                    f"If you're exploring new opportunities, I'd be glad to share details "
                    f"and learn what matters most to you."
                ),
            ],
            notes=(
                f"{DEMO_LABEL}. Personalise every message; never invent candidate "
                f"history. Context: {(details or 'none').strip()[:200]}"
            ),
            is_demo=True,
            estimated_cost_usd=0.0,
        )

    def _demo_screening(self, role_title: str, details: str) -> ScreeningResult:
        title = (role_title or "Role").strip() or "Role"
        return ScreeningResult(
            screening_criteria=[
                f"Evidence of impact in roles similar to {title}",
                "Relevant tools / domain keywords present (not keyword stuffing alone)",
                "Clear ownership examples (projects, metrics, or outcomes)",
                "Communication quality in the resume/CV and application materials",
            ],
            interview_questions=[
                f"**{DEMO_LABEL}** — Walk me through a recent project closest to this {title} role. What was your ownership?",
                "Tell me about a time priorities shifted mid-project. How did you adapt?",
                "How do you decide what 'good enough' looks like when time is limited?",
                "Describe a disagreement with a stakeholder and how you resolved it.",
                "What would you want to learn or improve in the first 90 days here?",
            ],
            red_flags=[
                "Vague ownership with no concrete outcomes",
                "Inability to explain trade-offs or past decisions",
                "Misalignment on location, compensation, or work style (after clarifying)",
            ],
            is_demo=True,
            estimated_cost_usd=0.0,
        )

    def _demo_scorecard(self, role_title: str, details: str) -> ScorecardResult:
        title = (role_title or "Role").strip() or "Role"
        return ScorecardResult(
            scorecard_dimensions=[
                f"Role-relevant craft / skills for {title}",
                "Problem-solving and judgment",
                "Communication and collaboration",
                "Ownership and delivery reliability",
                "Motivation / values alignment with the team",
            ],
            rating_scale=(
                f"**{DEMO_LABEL}**\n\n"
                "1 = Does not meet | 2 = Partial | 3 = Meets | 4 = Exceeds | 5 = Exceptional. "
                "Interviewers score independently first, then calibrate. "
                "Do not invent placement stats or guarantee outcomes."
            ),
            offer_tips=[
                "Confirm must-haves (comp band, start date, remote policy) before verbal offer",
                "Lead with role impact and growth, then share the full package clearly",
                "Leave room for a thoughtful candidate response window",
            ],
            closing_tips=[
                "Address remaining concerns promptly and honestly",
                "Keep the hiring manager aligned on fallback candidates",
                "Document acceptance terms in writing after verbal agreement",
            ],
            is_demo=True,
            estimated_cost_usd=0.0,
        )


def _as_str_list(value) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(v) for v in value if str(v).strip()]
    return [str(value)]
