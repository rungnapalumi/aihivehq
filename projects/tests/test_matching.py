"""Unit tests for the deterministic AIHive Projects matching engine."""

from projects.matching import (
    FORBIDDEN_SCORE_FIELDS,
    MATCH_WEIGHTS,
    assert_weights_valid,
    score_student_for_project,
)


SAMPLE_PROJECT = {
    "id": "P003",
    "required_skills": ["Computer Science", "Business", "IT"],
    "interest_tags": ["ai", "automation", "office", "workflow"],
    "hours_per_week": 10,
    "experience_tags": ["python", "process-mapping", "prototyping"],
    "learning_themes": ["ai tools", "automation", "change management"],
}


def _student(**overrides):
    base = {
        "id": "S-DEMO-01",
        "display_name": "Demo Student A",
        "technical_skills": ["Computer Science", "IT", "Python"],
        "soft_skills": ["Communication", "Teamwork"],
        "project_interests": ["ai", "automation", "data"],
        "availability_hours_per_week": 12,
        "experience_tags": ["python", "prototyping"],
        "learning_objectives": ["ai tools", "automation"],
        # Present but must never affect score:
        "gender": "X",
        "age": 99,
        "university_prestige": "elite-imaginary",
        "appearance": "irrelevant",
    }
    base.update(overrides)
    return base


def test_weights_sum_to_one():
    assert_weights_valid()
    assert abs(sum(MATCH_WEIGHTS.values()) - 1.0) < 1e-9
    assert MATCH_WEIGHTS["technical_skills"] == 0.35
    assert MATCH_WEIGHTS["project_interests"] == 0.25
    assert MATCH_WEIGHTS["availability"] == 0.20
    assert MATCH_WEIGHTS["relevant_experience"] == 0.10
    assert MATCH_WEIGHTS["learning_objectives"] == 0.10


def test_strong_match_scores_high():
    result = score_student_for_project(
        _student(technical_skills=["Computer Science", "IT", "Business", "Python"]),
        SAMPLE_PROJECT,
    )
    assert result.overall >= 70
    assert "technical_skills" in result.components
    assert result.components["technical_skills"] >= 0.9
    assert result.skill_gaps == ()


def test_weak_match_scores_lower():
    weak = _student(
        technical_skills=["Sports Science"],
        project_interests=["athletics"],
        availability_hours_per_week=2,
        experience_tags=["coaching"],
        learning_objectives=["nutrition"],
    )
    strong = score_student_for_project(_student(), SAMPLE_PROJECT)
    weak_result = score_student_for_project(weak, SAMPLE_PROJECT)
    assert weak_result.overall < strong.overall
    assert weak_result.overall < 45


def test_forbidden_fields_do_not_change_score():
    a = score_student_for_project(_student(gender="A", age=18, university_prestige="low"), SAMPLE_PROJECT)
    b = score_student_for_project(_student(gender="B", age=65, university_prestige="highest"), SAMPLE_PROJECT)
    assert a.overall == b.overall
    assert a.components == b.components
    for field in FORBIDDEN_SCORE_FIELDS:
        assert field  # documented and imported for UI/policy alignment


def test_explainability_includes_gaps_and_learning():
    result = score_student_for_project(
        _student(technical_skills=["Computer Science"]),
        SAMPLE_PROJECT,
    )
    assert result.skill_gaps
    assert result.recommended_learning
    assert result.strengths
    payload = result.as_dict()
    assert 0 <= payload["overall"] <= 100
    assert set(payload["components"]) == set(MATCH_WEIGHTS)


def test_complementary_team_suggestions():
    peers = [
        _student(id="S2", display_name="Demo Peer B", technical_skills=["Business", "Finance"]),
        _student(id="S3", display_name="Demo Peer C", technical_skills=["Marketing"]),
    ]
    result = score_student_for_project(
        _student(technical_skills=["Computer Science", "IT"]),
        SAMPLE_PROJECT,
        peer_profiles=peers,
    )
    assert any("Business" in c or "business" in c.lower() for c in result.complementary_profiles)


def test_availability_scaling():
    full = score_student_for_project(_student(availability_hours_per_week=12), SAMPLE_PROJECT)
    half = score_student_for_project(_student(availability_hours_per_week=5), SAMPLE_PROJECT)
    none = score_student_for_project(_student(availability_hours_per_week=0), SAMPLE_PROJECT)
    assert full.components["availability"] > half.components["availability"] > none.components["availability"]


def test_deterministic_repeatable():
    s = _student()
    a = score_student_for_project(s, SAMPLE_PROJECT)
    b = score_student_for_project(s, SAMPLE_PROJECT)
    assert a == b
