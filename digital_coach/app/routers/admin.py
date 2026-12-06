from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from app.templating import templates
from sqlalchemy import func, select

from app.config import settings
from app.dependencies import DbDep, require_admin
from app.models import AIUsageLog, AnalyticsEvent, CoachingSession, PaymentOrder, PaymentStatus, User
from app.services.analytics import ga4_snippet

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/ceo", response_class=HTMLResponse)
def ceo_dashboard(request: Request, db: DbDep, user: User = Depends(require_admin)):
    revenue_satang = db.scalar(
        select(func.coalesce(func.sum(PaymentOrder.amount_satang), 0)).where(
            PaymentOrder.status == PaymentStatus.successful,
            PaymentOrder.is_test.is_(False),
        )
    ) or 0
    test_revenue = db.scalar(
        select(func.coalesce(func.sum(PaymentOrder.amount_satang), 0)).where(
            PaymentOrder.status == PaymentStatus.successful,
            PaymentOrder.is_test.is_(True),
        )
    ) or 0
    ai_cost = db.scalar(select(func.coalesce(func.sum(AIUsageLog.estimated_cost_usd), 0.0))) or 0.0
    sessions = db.scalar(select(func.count()).select_from(CoachingSession)) or 0
    events = db.scalars(select(AnalyticsEvent).order_by(AnalyticsEvent.created_at.desc()).limit(50)).all()
    mode_counts = db.execute(
        select(CoachingSession.mode_slug, func.count()).group_by(CoachingSession.mode_slug)
    ).all()
    failed_payments = db.scalar(
        select(func.count()).select_from(PaymentOrder).where(PaymentOrder.status == PaymentStatus.failed)
    ) or 0
    succeeded = db.scalar(
        select(func.count()).select_from(PaymentOrder).where(PaymentOrder.status == PaymentStatus.successful)
    ) or 0
    checkout_started = db.scalar(
        select(func.count()).select_from(AnalyticsEvent).where(AnalyticsEvent.event_name == "checkout_started")
    ) or 0
    margin_thb = (revenue_satang / 100) * (1 - settings.fee_promptpay_rate) - ai_cost * 35
    return templates.TemplateResponse(
        request,
        "admin_ceo.html",
        {
            "user": user,
            "ga4": ga4_snippet(),
            "revenue_thb": revenue_satang / 100,
            "test_revenue_thb": test_revenue / 100,
            "ai_cost_usd": ai_cost,
            "sessions": sessions,
            "mode_counts": mode_counts,
            "failed_payments": failed_payments,
            "succeeded_payments": succeeded,
            "checkout_started": checkout_started,
            "conversion": (succeeded / checkout_started) if checkout_started else 0,
            "margin_thb": margin_thb,
            "budget_ceiling_thb": settings.annual_revenue_ceiling_thb,
            "events": events,
        },
    )


@router.post("/jobs/reconcile")
def reconcile_job(db: DbDep, user=Depends(require_admin)):
    from app.services.payments import reconcile_pending

    n = reconcile_pending(db)
    return {"reconciled": n}


@router.post("/jobs/retention")
def retention_job(db: DbDep, user=Depends(require_admin)):
    from app.services.retention import purge_old_conversations

    return {"purged_sessions": purge_old_conversations(db)}