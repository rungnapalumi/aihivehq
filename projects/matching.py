"""Deterministic, explainable student–project matching for AIHive Projects demo.

Weights (must sum to 1.0):
  Technical skills      35%
  Project interests     25%
  Availability          20%
  Relevant experience   10%
  Learning objectives   10%

Deliberately excludes gender, appearance, age, university prestige, and other
irrelevant personal characteristics from scoring.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

MATCH_WEIGHTS: dict[str, float] = {
    "technical_skills": 0.35,
    "project_interests": 0.25,
    "availability": 0.20,
    "relevant_experience": 0.10,
    "learning_objectives": 0.10,
}

# Soft skill / protected attributes that must never affect the score.
FORBIDDEN_SCORE_FIELDS = frozenset(
    {
        "gender",
        "appearance",
        "age",
        "university_prestige",
        "university_rank",
        "ethnicity",
        "nationality",
        "photo",
        "name",
    }
)


def _norm(items: Iterable[str] | None) -> set[str]:
    if not items:
        return set()
    return {str(x).strip().lower() for x in items if str(x).strip()}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _coverage(required: set[str], have: set[str]) -> float:
    """Fraction of required items covered by have (0–1). Empty required → 1.0."""
    if not required:
        return 1.0
    return len(required & have) / len(required)


def _availability_score(student_hours: float | int | None, required_hours: float | int | None) -> float:
    """How well student weekly hours meet project needs (0–1)."""
    if required_hours is None or required_hours <= 0:
        return 1.0
    if student_hours is None or student_hours <= 0:
        return 0.0
    ratio = float(student_hours) / float(required_hours)
    if ratio >= 1.0:
        return 1.0
    if ratio >= 0.75:
        return 0.85
    if ratio >= 0.5:
        return 0.6
    if ratio >= 0.25:
        return 0.35
    return 0.15


@dataclass(frozen=True)
class MatchBreakdown:
    overall: float
    components: Mapping[str, float]
    strengths: tuple[str, ...]
    skill_gaps: tuple[str, ...]
    recommended_learning: tuple[str, ...]
    complementary_profiles: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "overall": round(self.overall, 1),
            "components": {k: round(v * 100, 1) for k, v in self.components.items()},
            "strengths": list(self.strengths),
            "skill_gaps": list(self.skill_gaps),
            "recommended_learning": list(self.recommended_learning),
            "complementary_profiles": list(self.complementary_profiles),
        }


def score_student_for_project(
    student: Mapping,
    project: Mapping,
    *,
    peer_profiles: Sequence[Mapping] | None = None,
) -> MatchBreakdown:
    """Score a student against a project. Returns 0–100 overall and explainable parts.

    Expected student keys: technical_skills, soft_skills, project_interests,
    availability_hours_per_week, experience_tags, learning_objectives.
    Expected project keys: required_skills, interest_tags, hours_per_week,
    experience_tags, learning_themes.
    """
    for field in FORBIDDEN_SCORE_FIELDS:
        # Presence is fine for display; we simply never read these for scoring.
        _ = student.get(field)

    stu_skills = _norm(student.get("technical_skills"))
    proj_skills = _norm(project.get("required_skills"))
    skill_cov = _coverage(proj_skills, stu_skills)

    stu_interests = _norm(student.get("project_interests"))
    proj_interests = _norm(project.get("interest_tags") or project.get("required_skills"))
    interest_score = _jaccard(stu_interests, proj_interests)
    if not interest_score and proj_skills:
        # Soft fallback: partial credit when interests overlap required skills
        interest_score = 0.5 * _jaccard(stu_interests, proj_skills)

    avail = _availability_score(
        student.get("availability_hours_per_week"),
        project.get("hours_per_week"),
    )

    stu_exp = _norm(student.get("experience_tags"))
    proj_exp = _norm(project.get("experience_tags") or project.get("required_skills"))
    exp_score = _jaccard(stu_exp, proj_exp) if proj_exp else _coverage(proj_skills, stu_exp)

    stu_learn = _norm(student.get("learning_objectives"))
    proj_learn = _norm(project.get("learning_themes") or project.get("required_skills"))
    learn_score = _jaccard(stu_learn, proj_learn)
    if not learn_score and proj_skills:
        learn_score = 0.4 * _jaccard(stu_learn, proj_skills)

    components = {
        "technical_skills": skill_cov,
        "project_interests": interest_score,
        "availability": avail,
        "relevant_experience": exp_score,
        "learning_objectives": learn_score,
    }
    overall = 100.0 * sum(components[k] * MATCH_WEIGHTS[k] for k in MATCH_WEIGHTS)

    gaps = tuple(sorted(proj_skills - stu_skills))
    matched = tuple(sorted(proj_skills & stu_skills))

    strengths: list[str] = []
    if skill_cov >= 0.6:
        strengths.append("Strong technical skill coverage for required domains")
    if matched:
        strengths.append("Matched skills: " + ", ".join(matched[:5]))
    if interest_score >= 0.5:
        strengths.append("Project interests align with this challenge")
    if avail >= 0.85:
        strengths.append("Availability meets the project's weekly commitment")
    if exp_score >= 0.4:
        strengths.append("Relevant prior experience tags overlap")
    if learn_score >= 0.4:
        strengths.append("Learning objectives map to project themes")
    if not strengths:
        strengths.append("Exploratory fit — recommend mentoring support")

    learning = tuple(
        f"Complete a short primer on {gap}" for gap in gaps[:4]
    ) or ("Review the project brief and AI tool starter kit",)

    complementary: list[str] = []
    if peer_profiles:
        missing = set(gaps)
        for peer in peer_profiles:
            if peer.get("id") == student.get("id"):
                continue
            peer_skills = _norm(peer.get("technical_skills"))
            covers = missing & peer_skills
            if covers:
                complementary.append(
                    f"{peer.get('display_name', peer.get('id', 'Peer'))} covers: "
                    + ", ".join(sorted(covers)[:3])
                )
            if len(complementary) >= 3:
                break

    return MatchBreakdown(
        overall=overall,
        components=components,
        strengths=tuple(strengths),
        skill_gaps=gaps,
        recommended_learning=learning,
        complementary_profiles=tuple(complementary),
    )


def assert_weights_valid() -> None:
    total = sum(MATCH_WEIGHTS.values())
    if abs(total - 1.0) > 1e-9:
        raise AssertionError(f"MATCH_WEIGHTS must sum to 1.0, got {total}")
