"""
AIHive Tutor - Main Lesson Page
Interactive study session interface
"""
import streamlit as st
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aihive_coach.config import config
from tutor.database import tutor_db
from tutor.tutor_ai import tutor_ai
from tutor.models import StudySession
from tutor.lesson_flow import (
    combine_tutor_assistant_turn,
    is_lesson_wrap_up,
    resolve_lesson_topic,
    topic_is_valid,
)

# Separate keys: presets must not fight the typed custom-topic widget.
_TUTOR_CUSTOM_TOPIC_KEY = "tutor_custom_topic"
_TUTOR_PRESET_TOPIC_KEY = "tutor_preset_topic"


def show_topic_picker():
    """Show the topic and level selection interface"""
    st.title("📚 AIHive Tutor")
    
    # Subtitle changes based on mode
    if config.is_demo_mode():
        st.subheader("Learn step-by-step with a study tutor (demo)")
    else:
        st.subheader("Learn step-by-step with an AI study tutor")
    
    # Mode indicator
    if config.is_demo_mode():
        st.warning("⚠️ **Demo Mode** - Scripted responses (not AI-powered)")
    else:
        st.success(f"✅ **Real AI Active** - Powered by {config.OPENAI_MODEL}")
    
    st.markdown("---")
    
    # Topic selection
    st.markdown("### What do you want to learn today?")
    
    # Preset topics (for demo convenience) — write preset key, sync custom field, rerun
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("🌱 Photosynthesis", use_container_width=True, key="tutor_preset_photo"):
            st.session_state[_TUTOR_PRESET_TOPIC_KEY] = "Photosynthesis"
            st.session_state[_TUTOR_CUSTOM_TOPIC_KEY] = "Photosynthesis"
            st.rerun()
    
    with col2:
        if st.button("🐍 Python Programming", use_container_width=True, key="tutor_preset_python"):
            st.session_state[_TUTOR_PRESET_TOPIC_KEY] = "Python Programming"
            st.session_state[_TUTOR_CUSTOM_TOPIC_KEY] = "Python Programming"
            st.rerun()
    
    with col3:
        if st.button("🧮 Algebra", use_container_width=True, key="tutor_preset_algebra"):
            st.session_state[_TUTOR_PRESET_TOPIC_KEY] = "Algebra"
            st.session_state[_TUTOR_CUSTOM_TOPIC_KEY] = "Algebra"
            st.rerun()
    
    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
    
    # Custom topic input (own key — typing Fractions is not overwritten by presets)
    typed = st.text_input(
        "Or type your own topic:",
        key=_TUTOR_CUSTOM_TOPIC_KEY,
        placeholder="e.g., World War 2, Spanish verbs, Calculus, Climate change..."
    )
    
    # Level selection
    st.markdown("### Your level:")
    level = st.radio(
        "Choose your current knowledge level:",
        options=["Beginner", "Intermediate", "Advanced"],
        horizontal=True,
        key="tutor_level"
    )
    
    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
    
    # Start button
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        if st.button("🚀 Start Learning", type="primary", use_container_width=True, key="tutor_start_learning"):
            topic = resolve_lesson_topic(
                typed_topic=typed,
                preset_topic=st.session_state.get(_TUTOR_PRESET_TOPIC_KEY),
            )
            if not topic_is_valid(topic):
                st.error("Please enter a topic (at least 3 characters)")
            else:
                # Create new study session
                user_id = st.session_state.user_id
                session = tutor_db.create_study_session(user_id, topic, level)
                
                # Generate first lesson chunk
                first_message = tutor_ai.start_lesson(session)
                session.add_message("assistant", first_message, is_question=True)
                tutor_db.save_study_session(session)
                
                st.session_state.current_tutor_session_id = session.id
                st.rerun()


def show_lesson_interface():
    """Show the active lesson conversation"""
    session_id = st.session_state.get("current_tutor_session_id")
    
    if not session_id:
        show_topic_picker()
        return
    
    # Load session
    user_id = st.session_state.user_id
    session = tutor_db.get_study_session(session_id, user_id)
    
    if not session:
        st.error("Session not found")
        if st.button("Back to Topic Picker"):
            st.session_state.current_tutor_session_id = None
            st.rerun()
        return
    
    # Header
    st.title(f"📚 Learning: {session.topic}")
    st.caption(f"Level: {session.level} | Questions correct: {session.questions_answered_correctly}")
    
    # Mode indicator (compact)
    mode_text = "Demo Mode" if config.is_demo_mode() else "Real AI"
    st.caption(f"Mode: {mode_text}")
    
    # End lesson button
    col1, col2, col3 = st.columns([2, 1, 1])
    with col3:
        if st.button("✅ End Lesson", key="end_lesson_btn"):
            # Generate summary
            summary, questions = tutor_ai.generate_summary(session)
            session.mark_completed(summary, questions)
            tutor_db.save_study_session(session)
            st.session_state.show_tutor_summary = True
            st.rerun()
    
    with col2:
        if st.button("🏠 New Topic", key="new_topic_btn"):
            st.session_state.current_tutor_session_id = None
            st.rerun()
    
    st.markdown("---")
    
    # Show summary if completed
    if session.is_completed and st.session_state.get("show_tutor_summary", False):
        show_session_summary(session)
        return
    
    # Display conversation
    for msg in session.messages:
        if msg.role == "assistant":
            with st.chat_message("assistant", avatar="🤖"):
                st.markdown(msg.content)
        else:
            with st.chat_message("user", avatar="👤"):
                st.markdown(msg.content)
    
    # Input area
    user_input = st.chat_input("Type your answer here...", key="tutor_chat_input")
    
    if user_input:
        # Add user message
        session.add_message("user", user_input)
        
        # Check if last assistant message was a question
        if session.messages[-2].is_question:
            # Process as answer to question
            is_correct, feedback = tutor_ai.process_answer(session, user_input)
            
            if is_correct:
                session.questions_answered_correctly += 1
            else:
                session.questions_answered_incorrectly += 1
            
            # Include feedback in history for continue_lesson context, then collapse
            # to a single assistant bubble so the chat is not duplicate/out-of-order.
            session.add_message("assistant", feedback)
            next_chunk = tutor_ai.continue_lesson(session, is_correct)
            if session.messages and session.messages[-1].role == "assistant":
                session.messages.pop()

            if is_lesson_wrap_up(next_chunk):
                if feedback:
                    session.add_message("assistant", feedback)
                summary, questions = tutor_ai.generate_summary(session)
                session.mark_completed(summary, questions)
                st.session_state.show_tutor_summary = True
            else:
                combined, is_question = combine_tutor_assistant_turn(feedback, next_chunk)
                if combined:
                    session.add_message("assistant", combined, is_question=is_question)
                    session.chunks_completed += 1
        
        else:
            # General response (shouldn't happen often)
            session.add_message("assistant", "I see. Let's continue...")
        
        tutor_db.save_study_session(session)
        st.rerun()


def build_session_summary_view(session: StudySession) -> dict:
    """
    Pure view-model for the end-of-lesson summary.
    Keeps correct/incorrect counts and practice questions available for UI + tests.
    """
    return {
        "questions_correct": int(session.questions_answered_correctly or 0),
        "questions_incorrect": int(session.questions_answered_incorrectly or 0),
        "concepts_covered": int(session.chunks_completed or 0),
        "practice_questions": list(session.practice_questions or []),
        "summary_text": session.summary_text or "",
        "topic": session.topic,
    }


def show_session_summary(session: StudySession):
    """Display end-of-session summary with counts + practice questions near the top (mobile-friendly)."""
    view = build_session_summary_view(session)

    st.success("🎉 Lesson Complete!")

    # Stats first so correct/incorrect counts are visible on mobile without scrolling past a long summary
    st.markdown("## 📊 Your Results")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Questions Correct", view["questions_correct"])
    with col2:
        st.metric("Questions Incorrect", view["questions_incorrect"])
    with col3:
        st.metric("Concepts Covered", view["concepts_covered"])

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)

    # Practice questions next — required on the mobile summary screenshot
    st.markdown("## 🎯 Practice Questions for Review")
    if view["practice_questions"]:
        for i, q in enumerate(view["practice_questions"], 1):
            st.markdown(f"**{i}.** {q}")
    else:
        st.info("No practice questions were generated for this session.")

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)

    st.markdown("## 📝 What you learned")
    if view["summary_text"]:
        st.markdown(view["summary_text"])
    else:
        st.caption("Summary text is not available for this session.")

    st.markdown("<div style='height: 1.25rem;'></div>", unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    with col1:
        if st.button("📚 Start New Topic", use_container_width=True, type="primary"):
            st.session_state.current_tutor_session_id = None
            st.session_state.show_tutor_summary = False
            st.rerun()
    with col2:
        if st.button("📖 View My Study Sessions", use_container_width=True):
            st.session_state.navigation = "My Study Sessions"
            st.session_state.show_tutor_summary = False
            st.rerun()


def show_tutor_page():
    """Main entry point for tutor page"""
    if st.session_state.get("current_tutor_session_id"):
        show_lesson_interface()
    else:
        show_topic_picker()
