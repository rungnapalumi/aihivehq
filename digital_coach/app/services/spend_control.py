import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AIUsageLog, CoachingSession, SpendBudget


class SpendLimitExceeded(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


@dataclass
class SpendReservation:
    session_id: uuid.UUID
    reserved_usd: float


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_budget_row(db: Session) -> SpendBudget:
    budget = db.execute(select(SpendBudget).where(SpendBudget.id == 1).with_for_update()).scalar_one_or_none()
    if budget is None:
        db.add(SpendBudget(id=1, cumulative_spend_usd=0.0))
        db.flush()
        budget = db.execute(select(SpendBudget).where(SpendBudget.id == 1).with_for_update()).scalar_one_or_none()
    return budget


def reserve_spend_budget(db: Session, session_id: uuid.UUID, additional_usd: float) -> SpendReservation:
    budget = _ensure_budget_row(db)
    session = db.get(CoachingSession, session_id)
    if not session:
        raise SpendLimitExceeded("session_missing")

    if session.session_spend_usd + additional_usd > settings.ai_session_spend_limit_usd:
        raise SpendLimitExceeded("session_limit")

    day_start = _utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = _utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    daily = db.scalar(
        select(func.coalesce(func.sum(AIUsageLog.estimated_cost_usd), 0.0)).where(AIUsageLog.created_at >= day_start)
    ) or 0.0
    monthly = db.scalar(
        select(func.coalesce(func.sum(AIUsageLog.estimated_cost_usd), 0.0)).where(
            AIUsageLog.created_at >= month_start
        )
    ) or 0.0

    if daily + additional_usd > settings.ai_daily_spend_limit_usd:
        raise SpendLimitExceeded("daily_limit")
    if monthly + additional_usd > settings.ai_monthly_spend_limit_usd:
        raise SpendLimitExceeded("monthly_limit")
    if budget.cumulative_spend_usd + additional_usd > settings.ai_cumulative_cap_usd:
        raise SpendLimitExceeded("cumulative_cap")

    return SpendReservation(session_id=session_id, reserved_usd=additional_usd)


def commit_spend(db: Session, session_id: uuid.UUID, reservation: SpendReservation, actual_usd: float) -> None:
    budget = _ensure_budget_row(db)
    session = db.get(CoachingSession, session_id)
    if session:
        session.session_spend_usd += actual_usd
    budget.cumulative_spend_usd += actual_usd


# Back-compat helpers for older tests
def reserve_spend(db: Session, session: CoachingSession, additional_usd: float) -> SpendReservation:
    return reserve_spend_budget(db, session.id, additional_usd)


def record_spend(db: Session, session: CoachingSession, cost_usd: float) -> None:
    commit_spend(db, session.id, SpendReservation(session.id, cost_usd), cost_usd)


def can_accept_new_purchase(db: Session) -> bool:
    budget = db.get(SpendBudget, 1)
    if not budget:
        return True
    open_sessions = db.scalar(
        select(func.count()).select_from(CoachingSession).where(CoachingSession.summary_json.is_(None))
    ) or 0
    reserve = open_sessions * settings.ai_session_spend_limit_usd
    return budget.cumulative_spend_usd + reserve < settings.ai_cumulative_cap_usd