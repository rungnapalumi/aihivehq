"""
Data models for AIHive Head Hunting Agent
Session-only history — nothing is written to SQLite.
"""
from pydantic import BaseModel, Field
from typing import Optional, List, Literal
from datetime import datetime
import uuid


FeatureType = Literal[
    "role_intake",
    "sourcing",
    "screening",
    "scorecard",
]


class HeadHuntingRequest(BaseModel):
    """A single head-hunting request within a browser session"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    feature: FeatureType
    role_title: Optional[str] = None
    details: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class RoleIntakeResult(BaseModel):
    """Structured role intake / JD draft output"""
    clarifying_questions: List[str] = Field(default_factory=list)
    job_description: str = ""
    must_haves: List[str] = Field(default_factory=list)
    nice_to_haves: List[str] = Field(default_factory=list)
    is_demo: bool = False
    estimated_cost_usd: float = 0.0


class SourcingResult(BaseModel):
    """Sourcing strategy, Boolean strings, and outreach drafts"""
    sourcing_channels: List[str] = Field(default_factory=list)
    boolean_strings: List[str] = Field(default_factory=list)
    outreach_messages: List[str] = Field(default_factory=list)
    notes: str = ""
    is_demo: bool = False
    estimated_cost_usd: float = 0.0


class ScreeningResult(BaseModel):
    """Screening criteria and structured interview questions"""
    screening_criteria: List[str] = Field(default_factory=list)
    interview_questions: List[str] = Field(default_factory=list)
    red_flags: List[str] = Field(default_factory=list)
    is_demo: bool = False
    estimated_cost_usd: float = 0.0


class ScorecardResult(BaseModel):
    """Candidate evaluation scorecard and offer/closing tips"""
    scorecard_dimensions: List[str] = Field(default_factory=list)
    rating_scale: str = ""
    offer_tips: List[str] = Field(default_factory=list)
    closing_tips: List[str] = Field(default_factory=list)
    is_demo: bool = False
    estimated_cost_usd: float = 0.0


class HistoryEntry(BaseModel):
    """One history item kept in Streamlit session_state only"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    feature: FeatureType
    title: str
    result_markdown: str
    estimated_cost_usd: float = 0.0
    is_demo: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)
