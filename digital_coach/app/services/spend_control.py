import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    AIUsageLog,
    CoachingSession,
    Entitlement,
    SpendBudget,
    SpendReservation,
    SpendReservationStatus,
)


class SpendLimitExceeded(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


_CAP_LOCK = 7733001


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _active_reservation_filter():
    return SpendReservation.status.in_(
        [SpendReservationStatus.pending, SpendReservationStatus.uncertain]
    )


def _cumulative_reservation_filter():
    return SpendReservation.status.in_(
        [
            SpendReservationStatus.pending,
            SpendReservationStatus.uncertain,
            SpendReservationStatus.expired,
        ]
    )


def _sweep_expired_pending(db: Session) -> int:
    now = _utcnow()
    rows = db.scalars(
        select(SpendReservation).where(
            SpendReservation.status == SpendReservationStatus.pending,
            SpendReservation.expires_at < now,
        )
    ).all()
    for row in rows:
        row.status = SpendReservationStatus.expired
    return len(rows)


def sweep_expired_reservations(db: Session) -> int:
    count = _sweep_expired_pending(db)
    if count:
        db.commit()
    return count


def list_unreconciled_reservations(db: Session) -> list[SpendReservation]:
    return list(
        db.scalars(
            select(SpendReservation).where(
                SpendReservation.status.in_(
                    [
                        SpendReservationStatus.expired,
                        SpendReservationStatus.uncertain,
                        SpendReservationStatus.pending,
                    ]
                )
            )
        )
    )


def reconcile_reservation(db: Session, reservation_id: uuid.UUID, actual_usd: float) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _CAP_LOCK})
    res = db.get(SpendReservation, reservation_id, with_for_update=True)
    if not res:
        raise SpendLimitExceeded("reservation_invalid")
    budget = db.execute(select(SpendBudget).where(SpendBudget.id == 1).with_for_update()).scalar_one_or_none()
    if budget is None:
        db.add(SpendBudget(id=1, cumulative_spend_usd=0.0))
        budget = db.execute(select(SpendBudget).where(SpendBudget.id == 1).with_for_update()).scalar_one()
    session = db.get(CoachingSession, res.session_id)
    if session:
        session.session_spend_usd += actual_usd
    budget.cumulative_spend_usd += actual_usd
    res.status = SpendReservationStatus.committed
    db.commit()


def _sum_reserved(db: Session) -> float:
    return (
        db.scalar(
            select(func.coalesce(func.sum(SpendReservation.reserved_usd), 0.0)).where(
                _cumulative_reservation_filter()
            )
        )
        or 0.0
    )


def _settings():
    return get_settings()


def _pending_completion_reserve(db: Session) -> float:
    """Reserve worst-case spend for paid entitlements not yet started."""
    rows = db.execute(
        text(
            """
            SELECT count(*) FROM entitlements e
            WHERE NOT EXISTS (SELECT 1 FROM coaching_sessions s WHERE s.entitlement_id = e.id)
            """
        )
    ).scalar()
    return float(rows or 0) * _settings().ai_session_spend_limit_usd


def _session_reserved(db: Session, session_id: uuid.UUID) -> float:
    return (
        db.scalar(
            select(func.coalesce(func.sum(SpendReservation.reserved_usd), 0.0)).where(
                SpendReservation.session_id == session_id,
                _active_reservation_filter(),
            )
        )
        or 0.0
    )


def _check_caps(db: Session, session_id: uuid.UUID, additional_usd: float) -> None:
    session = db.execute(
        select(CoachingSession).where(CoachingSession.id == session_id).with_for_update()
    ).scalar_one_or_none()
    if not session:
        raise SpendLimitExceeded("session_missing")
    reserved = _sum_reserved(db)
    session_pending = _session_reserved(db, session_id)
    lim = _settings().ai_session_spend_limit_usd
    if session.session_spend_usd + session_pending + additional_usd > lim:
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
    cfg = _settings()
    if daily + reserved + additional_usd > cfg.ai_daily_spend_limit_usd:
        raise SpendLimitExceeded("daily_limit")
    if monthly + reserved + additional_usd > cfg.ai_monthly_spend_limit_usd:
        raise SpendLimitExceeded("monthly_limit")
    if cumulative + reserved + additional_usd > cfg.ai_cumulative_cap_usd:
        raise SpendLimitExceeded("cumulative_cap")


def create_spend_reservation(
    db: Session,
    session_id: uuid.UUID,
    reserved_usd: float,
    request_id: str | None = None,
    *,
    commit: bool = True,
) -> uuid.UUID:
    if request_id:
        existing = db.scalar(select(SpendReservation).where(SpendReservation.request_id == request_id))
        if existing:
            return existing.id
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _CAP_LOCK})
    if request_id:
        existing = db.scalar(select(SpendReservation).where(SpendReservation.request_id == request_id))
        if existing:
            return existing.id
    _sweep_expired_pending(db)
    db.flush()
    _check_caps(db, session_id, reserved_usd)
    row = SpendReservation(
        session_id=session_id,
        request_id=request_id,
        reserved_usd=reserved_usd,
        status=SpendReservationStatus.pending,
        expires_at=_utcnow() + timedelta(seconds=_settings().spend_reservation_ttl_seconds),
    )
    db.add(row)
    db.flush()
    if commit:
        db.commit()
    return row.id


def mark_reservation_uncertain(db: Session, reservation_id: uuid.UUID) -> None:
    res = db.get(SpendReservation, reservation_id)
    if res and res.status == SpendReservationStatus.pending:
        res.status = SpendReservationStatus.uncertain
        db.commit()


def commit_spend_reservation(
    db: Session, reservation_id: uuid.UUID, session_id: uuid.UUID, actual_usd: float
) -> None:
    reconcile_reservation(db, reservation_id, actual_usd)


def release_spend_reservation(db: Session, reservation_id: uuid.UUID) -> None:
    res = db.get(SpendReservation, reservation_id)
    if res and res.status == SpendReservationStatus.pending:
        res.status = SpendReservationStatus.released
        db.commit()


def _pending_checkout_reserve(db: Session) -> float:
    unpaid = db.scalar(
        text(
            """
            SELECT count(*) FROM payment_orders o
            WHERE NOT EXISTS (SELECT 1 FROM entitlements e WHERE e.payment_order_id = o.id)
            """
        )
    )
    return float(unpaid or 0) * _settings().ai_session_spend_limit_usd


def can_accept_new_purchase(db: Session) -> bool:
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _CAP_LOCK})
    budget = db.execute(select(SpendBudget).where(SpendBudget.id == 1).with_for_update()).scalar_one_or_none()
    if not budget:
        return True
    reserved = _sum_reserved(db)
    completion = _pending_completion_reserve(db)
    pending_orders = _pending_checkout_reserve(db)
    open_sessions = db.scalar(
        select(func.count()).select_from(CoachingSession).where(CoachingSession.summary_json.is_(None))
    ) or 0
    cfg = _settings()
    reserve = (
        open_sessions * cfg.ai_session_spend_limit_usd
        + reserved
        + completion
        + pending_orders
        + cfg.ai_session_spend_limit_usd
    )
    return budget.cumulative_spend_usd + reserve <= cfg.ai_cumulative_cap_usd