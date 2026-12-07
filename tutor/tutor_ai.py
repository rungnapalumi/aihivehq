"""
AIHive Tutor AI Logic
Handles both real AI (OpenAI) and labelled demo mode (scripted).
API failures return transparent TH/EN errors (no silent demo fallback).
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aihive_coach.config import config
from aihive_coach.openai_helper import (
    chat_completion,
    ServiceUnavailableError,
    SERVICE_UNAVAILABLE_MESSAGE,
)
from tutor.models import StudySession
from typing import Dict, Tuple, List

# Same per-session ceiling as Developer/Finance/Coach ($0.05). Do not raise.
SESSION_COST_LIMIT_USD = getattr(config, "SESSION_COST_LIMIT_USD", 0.05)


class TutorAI:
    """Tutor AI that adapts based on configuration"""

    def __init__(self):
        self.is_demo = config.is_demo_mode()
        self.client = None
        # Estimated spend per study session id (USD) for terra fallback gating
        self._session_spend_usd: Dict[str, float] = {}
        if not self.is_demo:
            try:
                import openai
                self.client = openai.OpenAI(api_key=config.OPENAI_API_KEY)
            except Exception:
                self.client = None

    def _session_spent(self, session_id: str) -> float:
        return float(self._session_spend_usd.get(session_id, 0.0))

    def _remaining_budget_usd(self, session_id: str) -> float:
        return max(0.0, SESSION_COST_LIMIT_USD - self._session_spent(session_id))

    def _record_spend(self, session_id: str, cost_usd: float) -> None:
        if cost_usd and cost_usd > 0:
            self._session_spend_usd[session_id] = self._session_spent(session_id) + float(cost_usd)

    def _over_session_cap(self, session_id: str) -> bool:
        return self._session_spent(session_id) >= SESSION_COST_LIMIT_USD

    def start_lesson(self, session: StudySession) -> str:
        """Generate the first explanation chunk and question"""
        if self.is_demo:
            return self._demo_start_lesson(session)
        return self._ai_start_lesson(session)

    def process_answer(self, session: StudySession, user_answer: str) -> Tuple[bool, str]:
        """
        Process user's answer to a check-for-understanding question.
        Returns: (is_correct, feedback_message)
        """
        if self.is_demo:
            return self._demo_process_answer(session, user_answer)
        return self._ai_process_answer(session, user_answer)

    def continue_lesson(self, session: StudySession, understood: bool) -> str:
        """
        Continue the lesson after user feedback.
        If understood=True: move to next chunk
        If understood=False: re-explain more simply
        """
        if self.is_demo:
            return self._demo_continue_lesson(session, understood)
        return self._ai_continue_lesson(session, understood)

    def generate_summary(self, session: StudySession) -> Tuple[str, List[str]]:
        """
        Generate end-of-session summary and 3 practice questions.
        Returns: (summary_text, [question1, question2, question3])
        """
        if self.is_demo:
            return self._demo_generate_summary(session)
        return self._ai_generate_summary(session)

    # Demo Mode Implementations

    def _demo_start_lesson(self, session: StudySession) -> str:
        """Demo mode: scripted first explanation"""
        topic = session.topic.lower()
        level = session.level

        explanations = {
            "photosynthesis": {
                "Beginner": "Photosynthesis is how plants make their own food using sunlight! 🌱☀️\n\nThink of a plant like a tiny factory. The leaves are like solar panels that catch sunlight. The plant also takes in water from its roots and carbon dioxide from the air. When sunlight hits the leaves, it powers a special process that turns water and CO2 into glucose (sugar) - that's the plant's food! As a bonus, the plant releases oxygen, which we breathe.\n\n**Check your understanding:** Why does a plant need sunlight? What happens if it doesn't get enough light?",
                "Intermediate": "Photosynthesis is the biochemical process where plants convert light energy into chemical energy stored in glucose.\n\nThe process occurs in chloroplasts and involves two stages: the light-dependent reactions (in the thylakoid membrane) and the Calvin cycle (in the stroma). Light energy splits water molecules, releasing oxygen and creating ATP and NADPH. These energy carriers then power the Calvin cycle, which fixes CO2 into glucose using the enzyme RuBisCO.\n\n**Check your understanding:** Where specifically in the chloroplast do the light-dependent reactions occur, and what are their main products?",
                "Advanced": "Photosynthesis represents a complex series of redox reactions converting electromagnetic radiation into chemical potential energy. The light reactions involve photosystems II and I in a Z-scheme electron transport chain, generating a proton gradient that drives ATP synthase while reducing NADP+. The Calvin-Benson cycle operates independently of light, utilizing RuBisCO to catalyze carbon fixation through carboxylation of ribulose-1,5-bisphosphate.\n\n**Check your understanding:** Explain why the quantum yield of photosynthesis is less than 100% and identify the primary efficiency bottlenecks in C3 plants."
            },
            "python": {
                "Beginner": "Python is a programming language that lets you give instructions to a computer! 🐍💻\n\nImagine you're teaching a robot to make a sandwich. You can't just say 'make a sandwich' - you need to break it down: 'pick up bread', 'spread peanut butter', 'add jelly', etc. That's what programming is! Python is a popular language because its instructions look almost like English, making it easier to learn.\n\nHere's your first Python code:\n```python\nprint('Hello World!')\n```\nThis tells the computer to display the text 'Hello World!' on the screen.\n\n**Check your understanding:** What do you think this code does?\n```python\nprint('My name is Alex')\n```",
                "Intermediate": "Python is a high-level, interpreted programming language emphasizing code readability and simplicity.\n\nKey features include dynamic typing, automatic memory management, and extensive standard libraries. Python uses indentation for code blocks rather than braces, making structure visually clear. The language supports multiple programming paradigms: procedural, object-oriented, and functional.\n\nExample of list comprehension:\n```python\nsquares = [x**2 for x in range(10)]\n```\n\n**Check your understanding:** Why is Python called 'interpreted' rather than 'compiled', and how does this affect execution speed?",
                "Advanced": "Python implements a reference-counted garbage collection system with cycle detection, operating on CPython's bytecode VM architecture. The Global Interpreter Lock (GIL) serializes thread execution, limiting true parallelism but simplifying memory management.\n\nThe descriptor protocol enables powerful metaprogramming:\n```python\nclass LazyProperty:\n    def __get__(self, obj, objtype=None):\n        if obj is None:\n            return self\n        return obj.__dict__.setdefault(self.func.__name__, self.func(obj))\n```\n\n**Check your understanding:** How does the descriptor protocol enable Python's @property decorator, and why is __get__ called on attribute access?"
            },
            "algebra": {
                "Beginner": "Algebra is a branch of mathematics where we use letters to represent numbers we don't know yet! 📐\n\nThink of algebra like a detective game. Someone tells you a clue: 'I'm thinking of a number. If you add 5 to it, you get 12. What's my number?' In algebra, we write this as: x + 5 = 12. The 'x' is our mystery number. By solving the puzzle (subtracting 5 from both sides), we find that x = 7!\n\nAlgebra is super useful because it helps us solve real problems. Want to figure out how much money you'll have after saving for 3 months? Algebra can help! Need to calculate how much pizza to order for a party? Algebra again!\n\n**Check your understanding:** If x + 3 = 10, what do you think x equals? How did you figure it out?",
                "Intermediate": "Algebra is the study of mathematical symbols and rules for manipulating these symbols. It's a powerful tool for modeling and solving real-world problems.\n\nKey concepts include variables (symbols representing unknown or changing values), expressions (combinations of variables and constants), equations (statements that two expressions are equal), and functions (relationships between inputs and outputs).\n\nFor example, the equation of a line y = mx + b uses variables: 'm' is the slope and 'b' is the y-intercept. This single equation can describe infinitely many different lines depending on the values of m and b.\n\n**Check your understanding:** In the equation 2x + 3 = 11, what steps would you take to solve for x?",
                "Advanced": "Algebra extends beyond elementary equation solving to encompass abstract algebraic structures: groups, rings, fields, vector spaces, and their morphisms. These structures satisfy specific axioms that enable generalized reasoning about mathematical operations.\n\nConsider a group (G, ∗) where ∗ is a binary operation satisfying closure, associativity, identity, and invertibility. The integers under addition form a group, as do non-zero reals under multiplication. This abstraction reveals deep structural similarities across seemingly disparate mathematical domains.\n\n**Check your understanding:** Why is the set of natural numbers under subtraction NOT a group, and which group axiom fails?"
            }
        }

        topic_key = None
        for key in explanations.keys():
            if key in topic:
                topic_key = key
                break

        if topic_key:
            return explanations[topic_key][level]

        default_no_placeholders = {
            "Beginner": f"Let's learn about {session.topic}! This is an exciting topic, and I'll help you understand it step by step.\n\nTo start with the basics: {session.topic} is a concept that appears in many areas. It's something you can learn and understand, even if it seems complex at first. The key is to break it down into smaller pieces and tackle them one at a time.\n\nThink about what you already know that might be related to this topic. Building on what you already understand makes learning easier!\n\n**Check your understanding:** What do you already know about {session.topic}, or what have you heard about it before?",
            "Intermediate": f"Welcome to learning about {session.topic}. At the {level} level, we'll explore the core concepts and their practical applications.\n\nThis topic builds on foundational knowledge and extends it to more complex scenarios. You'll learn not just what {session.topic} is, but also how to apply it effectively. Understanding the underlying principles will help you recognize when and how to use this knowledge.\n\nThe key is to understand both the theory and the practice - knowing the concept AND being able to use it in real situations.\n\n**Check your understanding:** Based on what you know so far, why do you think {session.topic} is important to learn?",
            "Advanced": f"Advanced study of {session.topic} requires deep analysis and critical thinking. We'll examine theoretical frameworks, explore edge cases, and consider nuanced interpretations.\n\nAt this level, you should be comfortable with the fundamentals and ready to explore the complexities, limitations, and advanced applications. We'll look at how experts in the field approach {session.topic} and what current research reveals.\n\nThe goal is not just to understand {session.topic}, but to develop expertise that allows you to analyze, evaluate, and potentially contribute to the field.\n\n**Check your understanding:** What aspects of {session.topic} do you find most challenging or interesting, and why?"
        }
        return default_no_placeholders[level]

    def _demo_process_answer(self, session: StudySession, user_answer: str) -> Tuple[bool, str]:
        """Demo mode: simple keyword-based answer evaluation"""
        answer_lower = user_answer.lower()

        if len(answer_lower) < 10:
            return (False, "That's a bit brief. Can you explain with a bit more detail?")

        negative_words = ["don't know", "not sure", "no idea", "confused", "help"]
        if any(word in answer_lower for word in negative_words):
            return (False, "It sounds like this part is tricky! No worries - let me explain it differently.")

        return (True, "Great answer! You're showing good understanding. Let's move forward!")

    def _demo_continue_lesson(self, session: StudySession, understood: bool) -> str:
        """Demo mode: continue or simplify explanation"""
        topic = session.topic.lower()

        if not understood:
            if "photosynthesis" in topic:
                return "Let me explain photosynthesis in a simpler way:\n\nThink of a plant like a kitchen. The leaves are like a stove that uses sunlight as the heat source. The plant brings in water (from the roots) and air (through tiny holes in leaves). When sunlight hits the leaves, it's like turning on the stove - the plant 'cooks' the water and air together to make sugar, which is the plant's food. As a bonus, the plant releases oxygen, which is what we breathe!\n\nDoes this make more sense now?\n\n**Let's try again:** In your own words, what does a plant need to make food?"
            elif "python" in topic:
                return "Let me explain Python in a simpler way:\n\nThink of Python like writing a recipe. Instead of telling a person what to do, you're writing instructions for a computer. The computer follows your recipe exactly. For example, if you write 'print(\"Hello\")', you're telling the computer: 'Please display the word Hello on the screen.' The computer does exactly that - nothing more, nothing less.\n\nDoes this make more sense now?\n\n**Let's try again:** What do you think the computer does when it sees print(\"Goodbye\")?"
            elif "algebra" in topic:
                return "Let me explain algebra in a simpler way:\n\nThink of algebra like a mystery box. You know something is inside the box (that's the variable, like 'x'), but you don't know what it is yet. The equation gives you clues. For example, 'x + 3 = 7' is like saying: 'Something plus 3 equals 7, what is that something?' You can figure it out: if adding 3 gives you 7, then the mystery number must be 4!\n\nDoes this make more sense now?\n\n**Let's try again:** Can you solve this mystery: x + 5 = 10?"
            else:
                return f"Let me explain {session.topic} in a simpler way:\n\nThink of it step by step. Instead of looking at the whole concept at once, let's break it down into smaller pieces. First, focus on the most basic part - what it is and why it matters. Then we can build up from there.\n\nDoes this make more sense now?\n\n**Let's try again:** Can you tell me what part of {session.topic} makes sense to you so far?"

        if session.chunks_completed >= 2:
            return "🎉 Excellent work! You've completed this lesson. Let me create a summary for you..."

        if "photosynthesis" in topic:
            return "Perfect! Now let's explore why photosynthesis is important:\n\nWithout photosynthesis, there would be no oxygen in our atmosphere, and plants wouldn't have food to grow. This means no plants, no oxygen, and no food for animals! Photosynthesis is literally what keeps most life on Earth alive.\n\n**Check your understanding:** Why would animals be in trouble if plants couldn't do photosynthesis?"
        elif "python" in topic:
            return "Perfect! Now let's explore variables in Python:\n\nVariables are like labeled boxes where you can store information. For example:\n```python\nname = \"Alice\"\nage = 25\n```\nHere, 'name' is a box holding the text \"Alice\", and 'age' is a box holding the number 25. You can use these boxes later in your code!\n\n**Check your understanding:** If you write `city = \"Paris\"`, what is stored in the 'city' variable?"
        elif "algebra" in topic:
            return "Perfect! Now let's explore why we use letters in algebra:\n\nLetters (like x, y, a, b) represent unknown numbers or numbers that can change. This is powerful because one equation can work for many situations! For example, 'distance = speed × time' works whether you're walking, driving, or flying - you just plug in different numbers for speed and time.\n\n**Check your understanding:** In the formula 'area = length × width', what do the letters represent?"
        else:
            return f"Perfect! Now let's explore another aspect of {session.topic}:\n\nWe've covered the basics. The next important thing to understand is how this applies in real situations. This concept appears in many areas, and understanding it helps you see patterns and solve problems more easily.\n\n**Check your understanding:** Can you think of a situation where {session.topic} might be useful?"

    def _demo_generate_summary(self, session: StudySession) -> Tuple[str, List[str]]:
        """Demo mode: generate summary and practice questions"""
        summary = f"""**What you learned about {session.topic}:**

You explored the fundamentals of {session.topic} at the {session.level} level. Through our conversation, you:
- Understood the core concepts
- Answered {session.questions_answered_correctly} questions correctly
- Demonstrated engagement with the material

Great job on completing this study session! 🎉"""

        questions = [
            f"Explain {session.topic} in your own words to someone who has never heard of it before.",
            f"What is the most important thing to remember about {session.topic}?",
            f"How would you apply {session.topic} in a real-world situation?"
        ]

        return (summary, questions)

    def _chat(
        self,
        messages,
        *,
        session: StudySession,
        max_completion_tokens: int,
        temperature: float,
        feature: str,
    ) -> str:
        if not self.client:
            raise ServiceUnavailableError(reason="openai_client_missing")
        if self._over_session_cap(session.id):
            raise ServiceUnavailableError(reason="session_cost_cap_reached")
        result = chat_completion(
            self.client,
            messages,
            max_completion_tokens=max_completion_tokens,
            temperature=temperature,
            reasoning_effort=config.OPENAI_REASONING_EFFORT,
            timeout=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
            remaining_budget_usd=self._remaining_budget_usd(session.id),
            feature=feature,
            fx_rate=config.FX_THB_PER_USD,
        )
        self._record_spend(session.id, result.estimated_cost_usd)
        return result.content

    def _ai_start_lesson(self, session: StudySession) -> str:
        """Real AI mode: use OpenAI to generate first explanation"""
        system_prompt = f"""You are AIHive Tutor, a patient and encouraging study tutor.

The learner wants to study: {session.topic}
Their level: {session.level}

Your teaching style:
- Explain in short, digestible chunks (3-4 paragraphs max)
- Use clear language appropriate for {session.level} level
- End EVERY response with a check-for-understanding question
- Be encouraging and supportive
- Use analogies when helpful

Start the first lesson chunk now. Explain the basics and ask ONE specific question to check understanding."""

        try:
            return self._chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "assistant", "content": "I'll help you learn! Let's start..."}
                ],
                session=session,
                max_completion_tokens=500,
                temperature=0.7,
                feature="tutor_start",
            )
        except ServiceUnavailableError:
            return SERVICE_UNAVAILABLE_MESSAGE

    def _ai_process_answer(self, session: StudySession, user_answer: str) -> Tuple[bool, str]:
        """Real AI mode: evaluate answer with OpenAI"""
        messages = [
            {"role": "system", "content": f"You are evaluating a learner's answer about {session.topic} ({session.level} level). Determine if they understood the concept. Respond with 'CORRECT: [encouraging feedback]' or 'INCORRECT: [gentle correction]'."}
        ]

        for msg in session.messages[-4:]:
            messages.append({"role": msg.role, "content": msg.content})

        messages.append({"role": "user", "content": user_answer})

        try:
            result = self._chat(
                messages,
                session=session,
                max_completion_tokens=200,
                temperature=0.6,
                feature="tutor_answer",
            )
        except ServiceUnavailableError:
            return (False, SERVICE_UNAVAILABLE_MESSAGE)

        if result.startswith("CORRECT"):
            feedback = result.replace("CORRECT:", "").strip()
            return (True, feedback)
        feedback = result.replace("INCORRECT:", "").strip()
        return (False, feedback)

    def _ai_continue_lesson(self, session: StudySession, understood: bool) -> str:
        """Real AI mode: continue or simplify with OpenAI"""
        messages = [
            {"role": "system", "content": f"""You are AIHive Tutor teaching {session.topic} ({session.level} level).

{'The learner understood the last concept. Continue to the next chunk.' if understood else 'The learner struggled. Re-explain the same concept more simply with a different analogy.'}

Keep it short (3-4 paragraphs). End with ONE check-for-understanding question.

If you've covered 3-4 chunks already, suggest wrapping up the lesson."""}
        ]

        for msg in session.messages[-6:]:
            messages.append({"role": msg.role, "content": msg.content})

        try:
            return self._chat(
                messages,
                session=session,
                max_completion_tokens=500,
                temperature=0.7,
                feature="tutor_continue",
            )
        except ServiceUnavailableError:
            return SERVICE_UNAVAILABLE_MESSAGE

    def _ai_generate_summary(self, session: StudySession) -> Tuple[str, List[str]]:
        """Real AI mode: generate summary with OpenAI"""
        conversation_text = "\n".join([f"{m.role}: {m.content[:100]}" for m in session.messages[-10:]])

        try:
            summary = self._chat(
                [
                    {"role": "system", "content": f"Summarize what the learner covered in this study session about {session.topic}. Be specific about key concepts. Keep it to 3-4 sentences."},
                    {"role": "user", "content": conversation_text}
                ],
                session=session,
                max_completion_tokens=300,
                temperature=0.6,
                feature="tutor_summary",
            )

            questions_text = self._chat(
                [
                    {"role": "system", "content": f"Generate exactly 3 practice questions about {session.topic} ({session.level} level) based on what was covered. Format as a simple numbered list."},
                    {"role": "user", "content": f"Session covered: {summary}"}
                ],
                session=session,
                max_completion_tokens=300,
                temperature=0.7,
                feature="tutor_questions",
            )
        except ServiceUnavailableError:
            return (SERVICE_UNAVAILABLE_MESSAGE, [])

        questions = []
        for line in questions_text.split('\n'):
            line = line.strip()
            if line and (line[0].isdigit() or line.startswith('-')):
                q = line.lstrip('0123456789.-) ').strip()
                if q:
                    questions.append(q)

        if len(questions) < 3:
            questions.extend([
                f"Explain {session.topic} in your own words.",
                f"What is one real-world application of {session.topic}?",
                f"What question do you still have about {session.topic}?"
            ])

        return (summary, questions[:3])


# Global tutor AI instance
tutor_ai = TutorAI()
