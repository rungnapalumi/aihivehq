"""
My Action Plans Page
View, edit, and review progress on action plans
"""
import csv
import io
import json
from datetime import date, datetime, timezone

import streamlit as st

from database import db
from models import ActionPlan


def _export_download_section(user_id: str, key_prefix: str = "plans"):
    """Show download controls for the current user's coaching data only."""
    st.markdown("## My data")
    st.markdown(
        "Download a copy of **your** coaching sessions and action plans from this "
        "browser session. Other people's data is not included."
    )

    export_json = db.export_user_data_json(user_id)
    csv_payload = db.export_user_data_csv(user_id)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    json_str = json.dumps(export_json, indent=2)
    session_count = len(export_json.get("sessions", []))
    plan_count = len(export_json.get("action_plans", []))

    col1, col2 = st.columns(2)
    with col1:
        st.download_button(
            label="Download JSON (sessions + plans)",
            data=json_str,
            file_name=f"aihive_coach_data_{timestamp}.json",
            mime="application/json",
            use_container_width=True,
            key=f"{key_prefix}_export_json",
            type="primary",
        )
        st.caption(f"{session_count} session(s), {plan_count} plan(s)")

    with col2:
        if csv_payload["action_plans"]:
            output = io.StringIO()
            writer = csv.DictWriter(
                output, fieldnames=list(csv_payload["action_plans"][0].keys())
            )
            writer.writeheader()
            writer.writerows(csv_payload["action_plans"])
            csv_str = output.getvalue()
        else:
            # Empty CSV with headers so the download still works
            csv_str = (
                "Goal,Key Insight,Next Action,Target Date,"
                "Success Indicator,Status,Created,Updated\n"
            )

        st.download_button(
            label="Download CSV (action plans)",
            data=csv_str,
            file_name=f"aihive_coach_action_plans_{timestamp}.csv",
            mime="text/csv",
            use_container_width=True,
            key=f"{key_prefix}_export_csv",
        )
        st.caption(f"{plan_count} action plan(s)")


def show_action_plans():
    """Display user's action plans"""
    
    # Mobile-friendly styling
    st.markdown("""
    <style>
    @media (max-width: 768px) {
        h1 { font-size: 1.5rem !important; }
        h2 { font-size: 1.3rem !important; }
        h3 { font-size: 1.1rem !important; }
        .stButton button { font-size: 0.9rem; padding: 0.5rem; }
    }
    </style>
    """, unsafe_allow_html=True)
    
    # Mobile quick navigation
    with st.expander("📱 Quick Navigation", expanded=False):
        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("🏠 Home", key="mobile_nav_home_plans", use_container_width=True):
                st.session_state.navigation = "Home"
                st.rerun()
        with col2:
            if st.button("💬 Start Coaching", key="mobile_nav_coaching_plans", use_container_width=True):
                st.session_state.navigation = "Start Coaching"
                st.rerun()
        with col3:
            if st.button("💡 Coach Info", key="mobile_nav_coach_plans", use_container_width=True):
                st.session_state.navigation = "AIHive Coach"
                st.rerun()
    
    st.title("📋 My Action Plans")

    user_id = st.session_state.user_id
    _export_download_section(user_id, key_prefix="plans")
    st.markdown("---")
    
    # Load user's action plans
    plans = db.list_action_plans(user_id)
    
    if not plans:
        st.info("""
        **You haven't created any action plans yet.**
        
        Start a coaching session to create your first plan!
        """)
        
        if st.button("Start Coaching Session", type="primary"):
            st.session_state.navigation = "Start Coaching"
            st.rerun()
        
        return
    
    # Display plans — expand the newest plan so goal/insight/action are readable on mobile
    for index, plan in enumerate(plans):
        show_action_plan_card(plan, expanded=(index == 0))


def show_action_plan_card(plan: ActionPlan, expanded: bool = False):
    """Display a single action plan card"""
    
    # Determine status (target_date may be unset)
    if plan.is_completed:
        status_badge = "✅ Completed"
        status_color = "#10b981"
    elif plan.target_date and plan.target_date < date.today():
        status_badge = "⚠️ Overdue"
        status_color = "#ef4444"
    else:
        status_badge = "🔄 In Progress"
        status_color = "#60a5fa"  # blue-400: WCAG AA on navy-900 ( #2563eb is 3.2:1 )
    
    # Card container — first plan can start expanded for mobile readability
    with st.expander(f"**{plan.goal[:60]}{'...' if len(plan.goal) > 60 else ''}**", expanded=expanded):
        
        st.markdown(f"<span style='color: {status_color}; font-weight: bold;'>{status_badge}</span>", 
                   unsafe_allow_html=True)
        
        # Check if in edit mode
        is_editing = st.session_state.get(f"editing_{plan.id}", False)
        
        if is_editing:
            show_edit_form(plan)
        else:
            show_plan_view(plan)


def show_plan_view(plan: ActionPlan):
    """Display read-only view of action plan"""
    
    st.markdown("### 🎯 My Goal")
    st.markdown(plan.goal)
    
    st.markdown("### 💡 My Key Insight")
    st.markdown(plan.key_insight)
    
    st.markdown("### ✅ My Next Action")
    st.markdown(plan.next_action)
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("### 📅 Target Date")
        if plan.target_date:
            st.markdown(f"**{plan.target_date.strftime('%B %d, %Y')}**")
            days_until = (plan.target_date - date.today()).days
            if days_until > 0:
                st.caption(f"({days_until} days from now)")
            elif days_until == 0:
                st.caption("(Today!)")
            else:
                st.caption(f"({abs(days_until)} days ago)")
        else:
            st.markdown("**Not set**")
    
    with col2:
        st.markdown("### 🎉 Success Indicator")
        st.markdown(plan.success_indicator)
    
    # Progress notes
    if plan.progress_notes:
        st.markdown("### 📝 Progress Notes")
        for i, note in enumerate(plan.progress_notes, 1):
            st.markdown(f"""
            <div class='progress-note'>
            <strong>Update {i}:</strong><br>
            {note}
            </div>
            """, unsafe_allow_html=True)
    
    # Metadata
    st.markdown("---")
    col1, col2 = st.columns(2)
    
    with col1:
        st.caption(f"Created: {plan.created_at.strftime('%Y-%m-%d %H:%M')}")
    
    with col2:
        if plan.last_reviewed_at:
            st.caption(f"Last Reviewed: {plan.last_reviewed_at.strftime('%Y-%m-%d %H:%M')}")
    
    # Action buttons
    st.markdown("---")
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("✏️ Edit", key=f"edit_{plan.id}", use_container_width=True):
            st.session_state[f"editing_{plan.id}"] = True
            st.rerun()
    
    with col2:
        if st.button("📝 Review Progress", key=f"review_{plan.id}", use_container_width=True):
            st.session_state[f"reviewing_{plan.id}"] = True
            st.rerun()
    
    with col3:
        if not plan.is_completed:
            if st.button("✅ Mark Complete", key=f"complete_{plan.id}", use_container_width=True):
                plan.is_completed = True
                plan.updated_at = datetime.utcnow()
                db.update_action_plan(plan)
                st.success("Action plan marked as complete!")
                st.rerun()
    
    # Progress review form
    if st.session_state.get(f"reviewing_{plan.id}", False):
        show_progress_review_form(plan)


def show_edit_form(plan: ActionPlan):
    """Display edit form for action plan"""
    
    with st.form(key=f"edit_form_{plan.id}"):
        goal = st.text_area("🎯 My Goal", value=plan.goal, height=100)
        key_insight = st.text_area("💡 My Key Insight", value=plan.key_insight, height=100)
        next_action = st.text_area("✅ My Next Action", value=plan.next_action, height=100)
        target_date = st.date_input(
            "📅 Target Date",
            value=plan.target_date or date.today(),
            min_value=date.today(),
        )
        success_indicator = st.text_area("🎉 Success Indicator", value=plan.success_indicator, height=100)
        
        col1, col2 = st.columns(2)
        
        with col1:
            if st.form_submit_button("💾 Save Changes", type="primary", use_container_width=True):
                plan.goal = goal
                plan.key_insight = key_insight
                plan.next_action = next_action
                plan.target_date = target_date
                plan.success_indicator = success_indicator
                plan.updated_at = datetime.now(timezone.utc)
                
                db.update_action_plan(plan)
                st.session_state[f"editing_{plan.id}"] = False
                st.success("Changes saved!")
                st.rerun()
        
        with col2:
            if st.form_submit_button("❌ Cancel", use_container_width=True):
                st.session_state[f"editing_{plan.id}"] = False
                st.rerun()


def show_progress_review_form(plan: ActionPlan):
    """Display progress review form"""
    
    st.markdown("### 📊 Progress Review")
    
    st.info("""
    **Reflect on your progress:**
    - What have you accomplished since creating this plan?
    - What obstacles did you encounter?
    - What's your next step?
    """)
    
    with st.form(key=f"progress_form_{plan.id}"):
        progress_note = st.text_area(
            "What progress have you made?",
            height=150,
            placeholder="Describe your progress, obstacles, and insights..."
        )
        
        col1, col2 = st.columns(2)
        
        with col1:
            if st.form_submit_button("💾 Save Progress Note", type="primary", use_container_width=True):
                if progress_note.strip():
                    plan.add_progress_note(progress_note.strip())
                    db.update_action_plan(plan)
                    st.session_state[f"reviewing_{plan.id}"] = False
                    st.success("Progress note saved!")
                    st.rerun()
                else:
                    st.warning("Please enter a progress note.")
        
        with col2:
            if st.form_submit_button("❌ Cancel", use_container_width=True):
                st.session_state[f"reviewing_{plan.id}"] = False
                st.rerun()
