from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AIUsageLog, CoachingSession, SpendBudget


class SpendLimitExceeded(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def reserve_spend(db: Session, session: CoachingSession, additional_usd: float) -> None:
    budget = db.get(SpendBudget, 1)
    if budget is None:
        budget = SpendBudget(id=1, cumulative_spend_usd=0.0)
        db.add(budget)
        db.flush()

    projected_session = session.session_spend_usd + additional_usd
    if projected_session > settings.ai_session_spend_limit_usd:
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


def record_spend(db: Session, session: CoachingSession, cost_usd: float) -> None:
    budget = db.get(SpendBudget, 1)
    if budget is None:
        budget = SpendBudget(id=1, cumulative_spend_usd=0.0)
        db.add(budget)
    budget.cumulative_spend_usd += cost_usd
    session.session_spend_usd += cost_usd


def can_accept_new_purchase(db: Session) -> bool:
    budget = db.get(SpendBudget, 1)
    if not budget:
        return True
    # Reserve headroom for paid sessions already open (rough heuristic)
    open_sessions = db.scalar(select(func.count()).select_from(CoachingSession).where(CoachingSession.summary_json.is_(None))) or 0
    reserve = open_sessions * settings.ai_session_spend_limit_usd
    return budget.cumulative_spend_usd + reserve < settings.ai_cumulative_cap_usd