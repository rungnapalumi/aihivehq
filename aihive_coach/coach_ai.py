"""
AI Coach Logic
Handles conversation with OpenAI API; demo mode only when explicitly opted-in / no key.
API failures return transparent TH/EN errors (no silent demo fallback).
"""
import random
import re
from typing import List, Dict, Optional
from datetime import date, timedelta
from openai import OpenAI
from config import config
from models import Message, CoachingSession, ActionPlan, APIUsageLog
from prompts import COACH_SYSTEM_PROMPT, CATEGORY_PROMPTS
from database import db
from language_match import reply_language_instruction
from openai_helper import (
    chat_completion,
    estimate_cost_usd,
    ServiceUnavailableError,
    SERVICE_UNAVAILABLE_MESSAGE,
)

# Tracking ceiling for terra FALLBACK gating only ($0.05, same as Dev/Finance).
# Does NOT hard-stop primary gpt-6-luna (DEF-07; main had no Coach dollar cap).
SESSION_COST_LIMIT_USD = getattr(config, "SESSION_COST_LIMIT_USD", 0.05)


class CoachAI:
    """AI Coach with OpenAI integration and labelled demo mode"""

    def __init__(self):
        self.demo_mode = config.is_demo_mode()
        self.client = None
        # Estimated spend per coaching session id (USD) for terra fallback gating
        self._session_spend_usd: Dict[str, float] = {}

        if not self.demo_mode:
            try:
                client_kwargs = {"api_key": config.OPENAI_API_KEY}
                if config.OPENAI_API_BASE:
                    client_kwargs["base_url"] = config.OPENAI_API_BASE
                self.client = OpenAI(**client_kwargs)
            except Exception as e:
                # Do not silently switch to demo when a key was configured
                print(f"OpenAI initialization failed: {type(e).__name__}. API path unavailable.")
                self.client = None

    def _session_spent(self, session_id: str) -> float:
        return float(self._session_spend_usd.get(session_id, 0.0))

    def _remaining_budget_usd(self, session_id: str) -> float:
        return max(0.0, SESSION_COST_LIMIT_USD - self._session_spent(session_id))

    def _record_spend(self, session_id: str, cost_usd: float) -> None:
        if cost_usd and cost_usd > 0:
            self._session_spend_usd[session_id] = self._session_spent(session_id) + float(cost_usd)

    def get_welcome_message(self, category: Optional[str] = None) -> str:
        """Generate welcome message"""
        base = "Hello! I'm your AIHive Coach. What would you like to work on today?"

        if category and category in CATEGORY_PROMPTS:
            base = (
                f"Hello! I'm your AIHive Coach. I see you've chosen to work on **{category}**. "
                "What specifically would you like to explore in this area today?"
            )

        return base

    async def get_response(self, session: CoachingSession, user_message: str) -> str:
        """
        Get coach response to user message
        Returns the assistant's response text
        """
        # Add user message to session
        session.add_message("user", user_message)

        # Check for crisis keywords (before any API call)
        if self._detect_crisis(user_message):
            response = self._get_crisis_response()
            session.add_message("assistant", response)
            return response

        # Get response based on mode
        if self.demo_mode:
            response = self._get_demo_response(session, user_message)
        else:
            response = await self._get_ai_response(session)

        # Add assistant response to session
        session.add_message("assistant", response)

        # Save session to database
        db.save_session(session)

        return response

    def _detect_crisis(self, text: str) -> bool:
        """Detect potential crisis language"""
        crisis_keywords = [
            "suicide", "suicidal", "kill myself", "end my life",
            "self-harm", "hurt myself", "want to die", "no reason to live"
        ]
        text_lower = text.lower()
        return any(keyword in text_lower for keyword in crisis_keywords)

    def _get_crisis_response(self) -> str:
        """Return crisis support response"""
        return f"""I hear that you're in distress, and I want you to know that your feelings are important. However, I'm an AI coaching tool and not equipped to provide the emergency support you need right now.

**Please reach out for immediate help:**

🇹🇭 **Thailand Mental Health Hotline:** {config.THAILAND_MENTAL_HEALTH_HOTLINE} (available 24/7)

🌍 **International:**
- Emergency services: 911 (US) or your local emergency number
- Crisis Text Line (US): Text HOME to 741741
- Samaritans (UK): 116 123

**Please consider speaking with a licensed mental health professional.** They are trained to provide the support you deserve.

If you're in immediate danger, please call emergency services right away. Your life matters."""

    async def _get_ai_response(self, session: CoachingSession) -> str:
        """Get response from OpenAI API — never silently falls back to demo."""
        if not self.client:
            return SERVICE_UNAVAILABLE_MESSAGE

        try:
            messages = self._build_message_history(session)
            # remaining_budget gates terra FALLBACK only — primary luna is uncapped
            # (matches main: rate limit + MAX_TOKENS only; DEF-07)
            result = chat_completion(
                self.client,
                messages,
                max_completion_tokens=config.MAX_TOKENS,
                temperature=config.TEMPERATURE,
                reasoning_effort=config.OPENAI_REASONING_EFFORT,
                timeout=config.OPENAI_TIMEOUT_SECONDS,
                max_retries=config.OPENAI_MAX_RETRIES,
                remaining_budget_usd=self._remaining_budget_usd(session.id),
                feature="coach_chat",
                fx_rate=config.FX_THB_PER_USD,
            )
            self._record_spend(session.id, result.estimated_cost_usd)

            if config.LOG_API_USAGE:
                log = APIUsageLog(
                    session_id=session.id,
                    model=result.model,
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                    total_tokens=result.total_tokens,
                    estimated_cost_usd=result.estimated_cost_usd,
                )
                db.log_api_usage(log)

            return result.content

        except ServiceUnavailableError:
            return SERVICE_UNAVAILABLE_MESSAGE
        except Exception as e:
            print(f"AI API error: {type(e).__name__}")
            return SERVICE_UNAVAILABLE_MESSAGE

    def _get_demo_response(self, session: CoachingSession, user_message: str) -> str:
        """Generate labelled demo mode response (heuristic) — opt-in / no-key only."""
        # Count user messages
        message_count = len([m for m in session.messages if m.role == "user"])

        # Extract key themes from user message
        message_lower = user_message.lower()

        # Early conversation: explore and clarify
        if message_count <= 2:
            if any(word in message_lower for word in ["want", "goal", "improve", "change"]):
                responses = [
                    "What specifically about that feels most important to you right now?",
                    "When you imagine that working out well, what does that look like?",
                    "What would be different in your life if you made progress on this?",
                ]
            elif any(word in message_lower for word in ["stuck", "struggling", "difficult", "hard"]):
                responses = [
                    "What's making this feel so challenging for you?",
                    "When did you first notice this becoming difficult?",
                    "What have you tried so far?",
                ]
            else:
                responses = [
                    "Tell me more about what brought this to mind today.",
                    "What makes this important to you right now?",
                    "Help me understand what you're hoping to explore here.",
                ]

        # Mid conversation: probe deeper
        elif message_count <= 5:
            if any(word in message_lower for word in ["because", "think", "feel", "believe"]):
                responses = [
                    "What evidence supports that view?",
                    "How certain are you about that? What would it take to test it?",
                    "Is that a fact, or could it be an assumption?",
                ]
            elif any(word in message_lower for word in ["can't", "won't", "never", "always"]):
                responses = [
                    "What's making you certain about that?",
                    "Has there ever been an exception to that rule?",
                    "What would need to change for a different outcome to be possible?",
                ]
            else:
                responses = [
                    "What else have you considered?",
                    "If you weren't the one facing this, what advice would you give?",
                    "What's really stopping you from taking action?",
                ]

        # Later conversation: move toward action
        else:
            responses = [
                "What feels like the most important next step for you?",
                "If you were to take action this week, what would that look like?",
                "What would you need in place to move forward with confidence?",
                "How will you know when you're making progress?",
            ]

        return random.choice(responses)

    def _build_message_history(self, session: CoachingSession) -> List[Dict[str, str]]:
        """Build message history for API call"""
        messages = [
            {"role": "system", "content": COACH_SYSTEM_PROMPT}
        ]

        # Add category context if present
        if session.category and session.category in CATEGORY_PROMPTS:
            messages.append({
                "role": "system",
                "content": CATEGORY_PROMPTS[session.category]
            })

        # Add conversation history
        for msg in session.messages:
            if msg.role != "system":
                messages.append({
                    "role": msg.role,
                    "content": msg.content
                })

        # Mirror the latest user message language (crisis path never reaches here).
        latest_user = next(
            (m.content for m in reversed(session.messages) if m.role == "user"),
            "",
        )
        if latest_user:
            messages.insert(
                1,
                {"role": "system", "content": reply_language_instruction(latest_user)},
            )

        return messages

    def generate_action_plan(
        self, session: CoachingSession, user_input: Optional[Dict] = None
    ) -> Optional[ActionPlan]:
        """
        Generate action plan from session.
        user_input can override specific fields.
        Returns None on API failure (DEF-05: do not stash error text as a draft plan).
        """
        if self.demo_mode or not self.client:
            if not self.demo_mode and not self.client:
                return None
            return self._generate_demo_action_plan(session, user_input)

        try:
            conversation_summary = "\n".join([
                f"{m.role.upper()}: {m.content}"
                for m in session.messages[-10:]
                if m.role != "system"
            ])

            prompt = f"""Based on this coaching conversation, generate a structured action plan with these exact fields:

CONVERSATION SUMMARY:
{conversation_summary}

Please extract and synthesize into this format:
GOAL: [Clear, specific outcome the user wants to achieve]
KEY_INSIGHT: [Main realization or learning from our conversation]
NEXT_ACTION: [Concrete first step with specific details]
TARGET_DATE: [Realistic date in YYYY-MM-DD format]
SUCCESS_INDICATOR: [How the user will know they succeeded]

Be specific, actionable, and use the user's own language where possible."""

            result = chat_completion(
                self.client,
                [{"role": "user", "content": prompt}],
                max_completion_tokens=min(config.MAX_TOKENS, 500),
                temperature=0.3,
                reasoning_effort=config.OPENAI_REASONING_EFFORT,
                timeout=config.OPENAI_TIMEOUT_SECONDS,
                max_retries=config.OPENAI_MAX_RETRIES,
                remaining_budget_usd=self._remaining_budget_usd(session.id),
                feature="coach_action_plan",
                fx_rate=config.FX_THB_PER_USD,
            )
            self._record_spend(session.id, result.estimated_cost_usd)

            plan_text = result.content
            parsed = self._parse_action_plan_text(plan_text)

            if user_input:
                parsed.update(user_input)

            target_date_str = parsed.get("target_date", (date.today() + timedelta(days=7)).isoformat())
            try:
                target_date_obj = date.fromisoformat(target_date_str)
            except Exception:
                target_date_obj = date.today() + timedelta(days=7)

            return ActionPlan(
                user_id=session.user_id,
                session_id=session.id,
                goal=parsed.get("goal", "Define my goal clearly"),
                key_insight=parsed.get("key_insight", "Reflection from our conversation"),
                next_action=parsed.get("next_action", "Take the first step"),
                target_date=target_date_obj,
                success_indicator=parsed.get("success_indicator", "Track my progress")
            )

        except ServiceUnavailableError:
            return None
        except Exception as e:
            print(f"Action plan generation error: {type(e).__name__}")
            return None

    def _generate_demo_action_plan(self, session: CoachingSession, user_input: Optional[Dict] = None) -> ActionPlan:
        """Generate a demo action plan with specific, measurable fields"""
        user_messages = [m.content for m in session.messages if m.role == "user"]
        conversation_text = " ".join(user_messages[-5:])

        goal = "Define clear goal based on conversation"
        key_insight = "Identify key realization from coaching session"
        next_action = "Schedule 30-minute session to outline first three steps"
        success_indicator = "Complete at least 2 of 3 outlined steps within one week"

        conversation_lower = conversation_text.lower()
        if any(word in conversation_lower for word in ["speak", "talk", "say", "communicate"]):
            goal = "Improve communication in specific context"
            next_action = "Prepare one talking point and share it in next team interaction"
            success_indicator = "Speak up at least once in next 3 meetings or conversations"
        elif any(word in conversation_lower for word in ["habit", "routine", "practice"]):
            goal = "Build sustainable habit or routine"
            next_action = "Set calendar reminder and complete action once tomorrow"
            success_indicator = "Complete action 5 out of 7 days this week"
        elif any(word in conversation_lower for word in ["decide", "choice", "option"]):
            goal = "Make informed decision on pending choice"
            next_action = "List pros and cons for top 2 options by end of day"
            success_indicator = "Make final decision and communicate it within 3 days"
        elif len(conversation_text) > 20:
            topic = conversation_text[:60].strip()
            goal = f"Take concrete action on: {topic}..."

        if user_input:
            goal = user_input.get("goal", goal)
            key_insight = user_input.get("key_insight", key_insight)
            next_action = user_input.get("next_action", next_action)
            success_indicator = user_input.get("success_indicator", success_indicator)

        target_date_obj = None
        if user_input and user_input.get("target_date"):
            try:
                target_date_obj = date.fromisoformat(user_input["target_date"])
            except Exception:
                target_date_obj = None

        return ActionPlan(
            user_id=session.user_id,
            session_id=session.id,
            goal=goal,
            key_insight=key_insight,
            next_action=next_action,
            target_date=target_date_obj,
            success_indicator=success_indicator
        )

    def _parse_action_plan_text(self, text: str) -> Dict[str, str]:
        """Parse action plan from AI response text"""
        result = {}

        patterns = {
            "goal": r"GOAL:\s*(.+?)(?=\nKEY_INSIGHT:|\nNEXT_ACTION:|\Z)",
            "key_insight": r"KEY_INSIGHT:\s*(.+?)(?=\nNEXT_ACTION:|\nTARGET_DATE:|\Z)",
            "next_action": r"NEXT_ACTION:\s*(.+?)(?=\nTARGET_DATE:|\nSUCCESS_INDICATOR:|\Z)",
            "target_date": r"TARGET_DATE:\s*(.+?)(?=\nSUCCESS_INDICATOR:|\Z)",
            "success_indicator": r"SUCCESS_INDICATOR:\s*(.+?)(?=\Z)"
        }

        for key, pattern in patterns.items():
            match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
            if match:
                result[key] = match.group(1).strip()

        return result

    def _estimate_cost(self, prompt_tokens: int, completion_tokens: int, model: str) -> float:
        """Estimate cost in USD based on token usage (delegates to shared pricing)."""
        return estimate_cost_usd(model, prompt_tokens, completion_tokens)


# Global coach instance
coach = CoachAI()
