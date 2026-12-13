"""
AIHive Head Hunting Agent — Streamlit UI
Four talent-acquisition workflows + session-only history. No SQLite writes.
"""
import streamlit as st
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aihive_coach.config import config
from aihive_coach.module_ui_state import (
    HEADHUNTING_COST_KEY,
    HEADHUNTING_RESULT_KEY,
    apply_headhunting_spend,
    isolate_active_module,
    set_module_result,
)
from headhunting.headhunting_ai import (
    HeadHuntingAI,
    CostGuardExceeded,
    DEFAULT_SESSION_COST_LIMIT_USD,
    DEMO_LABEL,
)
from headhunting.models import (
    RoleIntakeResult,
    SourcingResult,
    ScreeningResult,
    ScorecardResult,
    HistoryEntry,
)

STARTER_PROMPTS = {
    "role_intake": (
        "Mid-level Product Manager for a B2B SaaS team in Bangkok. "
        "Hybrid 3 days/week. Need roadmap ownership and stakeholder management."
    ),
    "sourcing": (
        "Senior Backend Engineer (Python/FastAPI), remote-friendly Thailand+SEA. "
        "Prefer fintech or high-scale API experience."
    ),
    "screening": (
        "Marketing Manager — 4+ years demand gen. Must show campaign ownership "
        "and Thai/English bilingual communication."
    ),
    "scorecard": (
        "Customer Success Lead. Evaluating finalists on ownership, empathy, "
        "and ability to drive renewals without overpromising."
    ),
}


def _get_ai() -> HeadHuntingAI:
    if "headhunting_ai_instance" not in st.session_state:
        st.session_state.headhunting_ai_instance = HeadHuntingAI()
    return st.session_state.headhunting_ai_instance


def _ensure_session_state():
    if "headhunting_history" not in st.session_state:
        st.session_state.headhunting_history = []
    if HEADHUNTING_COST_KEY not in st.session_state:
        st.session_state[HEADHUNTING_COST_KEY] = 0.0
    if HEADHUNTING_RESULT_KEY not in st.session_state:
        st.session_state[HEADHUNTING_RESULT_KEY] = None


def _add_history(entry: HistoryEntry):
    st.session_state.headhunting_history.insert(0, entry)
    st.session_state.headhunting_history = st.session_state.headhunting_history[:30]


def _record_success(result_md: str, cost_usd: float, history: HistoryEntry) -> None:
    apply_headhunting_spend(st.session_state, cost_usd)
    set_module_result(st.session_state, "headhunting", result_md)
    _add_history(history)
    st.rerun()


def _format_role_intake(result: RoleIntakeResult) -> str:
    lines = []
    if result.is_demo:
        lines.append(f"*{DEMO_LABEL}*")
        lines.append("")
    if result.clarifying_questions:
        lines.append("**Clarifying questions:**")
        for q in result.clarifying_questions:
            lines.append(f"- {q}")
        lines.append("")
    lines.append("**Job description draft:**")
    lines.append(result.job_description)
    lines.append("")
    if result.must_haves:
        lines.append("**Must-haves:**")
        for item in result.must_haves:
            lines.append(f"- {item}")
        lines.append("")
    if result.nice_to_haves:
        lines.append("**Nice-to-haves:**")
        for item in result.nice_to_haves:
            lines.append(f"- {item}")
    return "\n".join(lines)


def _format_sourcing(result: SourcingResult) -> str:
    lines = []
    if result.is_demo:
        lines.append(f"*{DEMO_LABEL}*")
        lines.append("")
    if result.sourcing_channels:
        lines.append("**Sourcing channels:**")
        for c in result.sourcing_channels:
            lines.append(f"- {c}")
        lines.append("")
    if result.boolean_strings:
        lines.append("**Boolean / search strings:**")
        for s in result.boolean_strings:
            lines.append(f"- `{s}`")
        lines.append("")
    if result.outreach_messages:
        lines.append("**Outreach drafts:**")
        for i, msg in enumerate(result.outreach_messages, 1):
            lines.append(f"**Draft {i}:**")
            lines.append(msg)
            lines.append("")
    if result.notes:
        lines.append(f"**Notes:** {result.notes}")
    return "\n".join(lines)


def _format_screening(result: ScreeningResult) -> str:
    lines = []
    if result.is_demo:
        lines.append(f"*{DEMO_LABEL}*")
        lines.append("")
    if result.screening_criteria:
        lines.append("**Screening criteria:**")
        for c in result.screening_criteria:
            lines.append(f"- {c}")
        lines.append("")
    if result.interview_questions:
        lines.append("**Interview questions:**")
        for i, q in enumerate(result.interview_questions, 1):
            lines.append(f"{i}. {q}")
        lines.append("")
    if result.red_flags:
        lines.append("**Watch-outs:**")
        for r in result.red_flags:
            lines.append(f"- {r}")
    return "\n".join(lines)


def _format_scorecard(result: ScorecardResult) -> str:
    lines = []
    if result.is_demo:
        lines.append(f"*{DEMO_LABEL}*")
        lines.append("")
    if result.scorecard_dimensions:
        lines.append("**Scorecard dimensions:**")
        for d in result.scorecard_dimensions:
            lines.append(f"- {d}")
        lines.append("")
    if result.rating_scale:
        lines.append("**Rating scale:**")
        lines.append(result.rating_scale)
        lines.append("")
    if result.offer_tips:
        lines.append("**Offer tips:**")
        for t in result.offer_tips:
            lines.append(f"- {t}")
        lines.append("")
    if result.closing_tips:
        lines.append("**Closing tips:**")
        for t in result.closing_tips:
            lines.append(f"- {t}")
    return "\n".join(lines)


def show_headhunting_page():
    """Main Head Hunting Agent page."""
    _ensure_session_state()
    isolate_active_module(st.session_state, "headhunting")
    ai = _get_ai()

    st.title("🎯 AIHive Head Hunting")
    if config.is_demo_mode() or ai.is_demo:
        st.subheader("Talent acquisition workflows (demo)")
        st.warning(f"⚠️ **{DEMO_LABEL}**")
    else:
        st.subheader("Talent acquisition workflows")
        st.success(f"✅ Real model active — {config.OPENAI_MODEL} (server-side key)")

    st.info(
        "🤖 **AI assistant note.** AIHive Head Hunting is a practical drafting aid "
        "for recruiters and hiring managers — not a licensed recruiter, employment "
        "lawyer, or placement guarantee. It does not invent testimonials, user counts, "
        "partnerships, or certifications. Review all outputs before use. "
        "Reply language follows what you write (Thai or English)."
    )

    spend = float(st.session_state.get(HEADHUNTING_COST_KEY, 0.0) or 0.0)
    st.caption(
        "History is session-only in this browser tab. Nothing is saved to the shared database. "
        f"Session estimated spend: ${spend:.6f} "
        f"/ ${DEFAULT_SESSION_COST_LIMIT_USD:.2f} limit"
    )

    tab_jd, tab_source, tab_screen, tab_score, tab_history = st.tabs(
        [
            "Role & JD",
            "Sourcing & Outreach",
            "Screening & Interviews",
            "Scorecard & Offer",
            "Session History",
        ]
    )

    with tab_jd:
        _show_role_intake(ai)
    with tab_source:
        _show_sourcing(ai)
    with tab_screen:
        _show_screening(ai)
    with tab_score:
        _show_scorecard(ai)
    with tab_history:
        _show_history()

    latest = st.session_state.get(HEADHUNTING_RESULT_KEY)
    if latest:
        st.markdown("---")
        st.markdown("## Latest result")
        st.markdown(latest)


def _role_form(form_key: str, starter_key: str):
    with st.form(form_key):
        role_title = st.text_input(
            "Role title",
            placeholder="e.g. Senior Product Manager",
            key=f"{form_key}_title",
        )
        details = st.text_area(
            "Context / notes",
            height=160,
            placeholder=STARTER_PROMPTS[starter_key],
            key=f"{form_key}_details",
        )
        submitted = st.form_submit_button(
            "Generate", type="primary", use_container_width=True
        )
    return submitted, role_title, details


def _show_role_intake(ai: HeadHuntingAI):
    st.markdown("### Role intake & job description")
    st.caption(
        "Capture role context, clarify gaps, and draft a practical JD with must-haves."
    )
    st.markdown(f"*Starter idea:* {STARTER_PROMPTS['role_intake']}")

    submitted, role_title, details = _role_form(
        "headhunting_role_intake", "role_intake"
    )
    if not submitted:
        return
    if not role_title or not role_title.strip():
        st.error("Please enter a role title.")
        return
    if not details or not details.strip():
        st.error("Please add some role context or notes.")
        return
    try:
        with st.spinner("Drafting role intake…"):
            result = ai.draft_role_intake(
                role_title=role_title.strip(),
                details=details.strip(),
                session_cost_usd=float(
                    st.session_state.get(HEADHUNTING_COST_KEY, 0.0) or 0.0
                ),
            )
        md = _format_role_intake(result)
        _record_success(
            md,
            result.estimated_cost_usd,
            HistoryEntry(
                feature="role_intake",
                title=f"Role & JD — {role_title.strip()}",
                result_markdown=md,
                estimated_cost_usd=result.estimated_cost_usd,
                is_demo=result.is_demo,
            ),
        )
    except CostGuardExceeded as exc:
        st.error(
            f"Session cost limit reached (${exc.limit:.2f}). "
            "Refresh the page to start a new session."
        )


def _show_sourcing(ai: HeadHuntingAI):
    st.markdown("### Sourcing strategy & outreach")
    st.caption(
        "Channels, Boolean/search strings, and candidate outreach message drafts."
    )
    st.markdown(f"*Starter idea:* {STARTER_PROMPTS['sourcing']}")

    submitted, role_title, details = _role_form(
        "headhunting_sourcing", "sourcing"
    )
    if not submitted:
        return
    if not role_title or not role_title.strip():
        st.error("Please enter a role title.")
        return
    if not details or not details.strip():
        st.error("Please add sourcing context or notes.")
        return
    try:
        with st.spinner("Building sourcing plan…"):
            result = ai.draft_sourcing(
                role_title=role_title.strip(),
                details=details.strip(),
                session_cost_usd=float(
                    st.session_state.get(HEADHUNTING_COST_KEY, 0.0) or 0.0
                ),
            )
        md = _format_sourcing(result)
        _record_success(
            md,
            result.estimated_cost_usd,
            HistoryEntry(
                feature="sourcing",
                title=f"Sourcing — {role_title.strip()}",
                result_markdown=md,
                estimated_cost_usd=result.estimated_cost_usd,
                is_demo=result.is_demo,
            ),
        )
    except CostGuardExceeded as exc:
        st.error(
            f"Session cost limit reached (${exc.limit:.2f}). "
            "Refresh the page to start a new session."
        )


def _show_screening(ai: HeadHuntingAI):
    st.markdown("### Screening criteria & interview questions")
    st.caption(
        "Resume/CV screening criteria, structured interview questions, and watch-outs."
    )
    st.markdown(f"*Starter idea:* {STARTER_PROMPTS['screening']}")

    submitted, role_title, details = _role_form(
        "headhunting_screening", "screening"
    )
    if not submitted:
        return
    if not role_title or not role_title.strip():
        st.error("Please enter a role title.")
        return
    if not details or not details.strip():
        st.error("Please add screening context or notes.")
        return
    try:
        with st.spinner("Building screening pack…"):
            result = ai.draft_screening(
                role_title=role_title.strip(),
                details=details.strip(),
                session_cost_usd=float(
                    st.session_state.get(HEADHUNTING_COST_KEY, 0.0) or 0.0
                ),
            )
        md = _format_screening(result)
        _record_success(
            md,
            result.estimated_cost_usd,
            HistoryEntry(
                feature="screening",
                title=f"Screening — {role_title.strip()}",
                result_markdown=md,
                estimated_cost_usd=result.estimated_cost_usd,
                is_demo=result.is_demo,
            ),
        )
    except CostGuardExceeded as exc:
        st.error(
            f"Session cost limit reached (${exc.limit:.2f}). "
            "Refresh the page to start a new session."
        )


def _show_scorecard(ai: HeadHuntingAI):
    st.markdown("### Evaluation scorecard & offer tips")
    st.caption(
        "Scorecard dimensions, rating scale, and practical offer/closing reminders."
    )
    st.markdown(f"*Starter idea:* {STARTER_PROMPTS['scorecard']}")

    submitted, role_title, details = _role_form(
        "headhunting_scorecard", "scorecard"
    )
    if not submitted:
        return
    if not role_title or not role_title.strip():
        st.error("Please enter a role title.")
        return
    if not details or not details.strip():
        st.error("Please add evaluation or offer context.")
        return
    try:
        with st.spinner("Building scorecard…"):
            result = ai.draft_scorecard(
                role_title=role_title.strip(),
                details=details.strip(),
                session_cost_usd=float(
                    st.session_state.get(HEADHUNTING_COST_KEY, 0.0) or 0.0
                ),
            )
        md = _format_scorecard(result)
        _record_success(
            md,
            result.estimated_cost_usd,
            HistoryEntry(
                feature="scorecard",
                title=f"Scorecard — {role_title.strip()}",
                result_markdown=md,
                estimated_cost_usd=result.estimated_cost_usd,
                is_demo=result.is_demo,
            ),
        )
    except CostGuardExceeded as exc:
        st.error(
            f"Session cost limit reached (${exc.limit:.2f}). "
            "Refresh the page to start a new session."
        )


def _show_history():
    st.markdown("### Session history")
    history = st.session_state.get("headhunting_history") or []
    if not history:
        st.info("No Head Hunting results yet in this browser session.")
        return
    for entry in history:
        label = "demo" if entry.is_demo else "model"
        with st.expander(
            f"{entry.title} · {label} · ${entry.estimated_cost_usd:.6f}",
            expanded=False,
        ):
            st.markdown(entry.result_markdown)
