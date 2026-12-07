"""Offline tests for Tutor topic resolution and single-bubble replies."""
from tutor.lesson_flow import (
    combine_tutor_assistant_turn,
    is_lesson_wrap_up,
    resolve_lesson_topic,
    topic_is_valid,
)


def test_custom_topic_fractions_wins_over_algebra_preset():
    topic = resolve_lesson_topic(typed_topic="Fractions", preset_topic="Algebra")
    assert topic == "Fractions"
    assert topic_is_valid(topic)


def test_preset_used_when_custom_empty():
    assert resolve_lesson_topic(typed_topic="  ", preset_topic="Algebra") == "Algebra"
    assert resolve_lesson_topic(typed_topic=None, preset_topic="Photosynthesis") == (
        "Photosynthesis"
    )


def test_topic_validation_min_length():
    assert not topic_is_valid("ab")
    assert topic_is_valid("abc")
    assert topic_is_valid("Fractions")


def test_combine_tutor_turn_single_bubble():
    msg, is_question = combine_tutor_assistant_turn(
        "That's right!",
        "Solve for x: x + 3 = 8. What is x?",
    )
    assert is_question is True
    assert msg is not None
    assert msg.count("That's right!") == 1
    assert "Solve for x" in msg
    # One combined message — not two separate strings the UI would append twice
    assert "\n\n" in msg


def test_wrap_up_returns_feedback_only():
    msg, is_question = combine_tutor_assistant_turn(
        "Great work!",
        "🎉 Excellent work! You've completed this lesson. Let me create a summary for you...",
    )
    assert is_question is False
    assert msg == "Great work!"
    assert is_lesson_wrap_up(
        "Excellent work! You've completed this lesson. Summary next."
    )
