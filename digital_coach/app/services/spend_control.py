import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AIUsageLog, CoachingSession, SpendBudget, SpendReservation, SpendReservationStatus


class SpendLimitExceeded(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sweep_expired_reservations(db: Session) -> int:
    now = _utcnow()
    rows = db.scalars(
        select(SpendReservation).where(
            SpendReservation.status == SpendReservationStatus.pending,
            SpendReservation.expires_at < now,
        )
    ).all()
    for row in rows:
        row.status = SpendReservationStatus.expired
    db.commit()
    return len(rows)


def _budget_row(db: Session) -> SpendBudget:
    budget = db.execute(select(SpendBudget).where(SpendBudget.id == 1).with_for_update()).scalar_one_or_none()
    if budget is None:
        db.add(SpendBudget(id=1, cumulative_spend_usd=0.0))
        db.flush()
        budget = db.execute(select(SpendBudget).where(SpendBudget.id == 1).with_for_update()).scalar_one()
    return budget


def _check_limits(db: Session, session_id: uuid.UUID, additional_usd: float) -> None:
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
    budget = db.get(SpendBudget, 1)
    cumulative = budget.cumulative_spend_usd if budget else 0.0
    pending = db.scalar(
        select(func.coalesce(func.sum(SpendReservation.reserved_usd), 0.0)).where(
            SpendReservation.status == SpendReservationStatus.pending
        )
    ) or 0.0
    if daily + additional_usd > settings.ai_daily_spend_limit_usd:
        raise SpendLimitExceeded("daily_limit")
    if monthly + additional_usd > settings.ai_monthly_spend_limit_usd:
        raise SpendLimitExceeded("monthly_limit")
    if cumulative + pending + additional_usd > settings.ai_cumulative_cap_usd:
        raise SpendLimitExceeded("cumulative_cap")


def create_spend_reservation(db: Session, session_id: uuid.UUID, reserved_usd: float) -> uuid.UUID:
    sweep_expired_reservations(db)
    _check_limits(db, session_id, reserved_usd)
    row = SpendReservation(
        session_id=session_id,
        reserved_usd=reserved_usd,
        status=SpendReservationStatus.pending,
        expires_at=_utcnow() + timedelta(seconds=settings.spend_reservation_ttl_seconds),
    )
    db.add(row)
    db.commit()
    return row.id


def commit_spend_reservation(
    db: Session, reservation_id: uuid.UUID, session_id: uuid.UUID, actual_usd: float
) -> None:
    budget = _budget_row(db)
    res = db.get(SpendReservation, reservation_id, with_for_update=True)
    if not res or res.status != SpendReservationStatus.pending:
        raise SpendLimitExceeded("reservation_invalid")
    session = db.get(CoachingSession, session_id)
    if session:
        session.session_spend_usd += actual_usd
    budget.cumulative_spend_usd += actual_usd
    res.status = SpendReservationStatus.committed
    db.commit()


def release_spend_reservation(db: Session, reservation_id: uuid.UUID) -> None:
    res = db.get(SpendReservation, reservation_id)
    if res and res.status == SpendReservationStatus.pending:
        res.status = SpendReservationStatus.released
        db.commit()


def can_accept_new_purchase(db: Session) -> bool:
    budget = db.get(SpendBudget, 1)
    if not budget:
        return True
    pending = db.scalar(
        select(func.coalesce(func.sum(SpendReservation.reserved_usd), 0.0)).where(
            SpendReservation.status == SpendReservationStatus.pending
        )
    ) or 0.0
    open_sessions = db.scalar(
        select(func.count()).select_from(CoachingSession).where(CoachingSession.summary_json.is_(None))
    ) or 0
    reserve = open_sessions * settings.ai_session_spend_limit_usd + pending
    return budget.cumulative_spend_usd + reserve < settings.ai_cumulative_cap_usd