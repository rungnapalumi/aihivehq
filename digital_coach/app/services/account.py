import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    AIUsageLog,
    AnalyticsEvent,
    CoachingMessage,
    CoachingSession,
    Entitlement,
    MagicLinkToken,
    PaymentOrder,
    User,
)
from app.services.encryption import decrypt_text


def export_user_data(db: Session, user_id: uuid.UUID) -> dict:
    user = db.get(User, user_id)
    if not user:
        return {}
    orders = db.scalars(select(PaymentOrder).where(PaymentOrder.user_id == user_id)).all()
    ents = db.scalars(select(Entitlement).where(Entitlement.user_id == user_id)).all()
    sessions = db.scalars(select(CoachingSession).where(CoachingSession.user_id == user_id)).all()
    session_ids = [s.id for s in sessions]
    messages = []
    if session_ids:
        messages = db.scalars(select(CoachingMessage).where(CoachingMessage.session_id.in_(session_ids))).all()
    return {
        "user": {"email": user.email, "locale": user.locale, "created_at": user.created_at.isoformat()},
        "payment_orders": [
            {
                "id": str(o.id),
                "external_order_id": o.external_order_id,
                "status": o.status.value,
                "amount_satang": o.amount_satang,
                "is_test": o.is_test,
            }
            for o in orders
        ],
        "entitlements": [{"messages_remaining": e.messages_remaining, "mode": e.mode_slug} for e in ents],
        "sessions": [{"id": str(s.id), "mode": s.mode_slug, "summary": s.summary_json} for s in sessions],
        "messages": [
            {
                "session_id": str(m.session_id),
                "status": m.status.value,
                "credit_deducted": m.credit_deducted,
                "user_text": decrypt_text(m.user_text),
                "assistant_text": decrypt_text(m.assistant_text),
            }
            for m in messages
        ],
    }


def delete_user_account(db: Session, user_id: uuid.UUID) -> None:
    """Delete coaching conversation data; retain payment_orders for accounting."""
    session_ids = list(db.scalars(select(CoachingSession.id).where(CoachingSession.user_id == user_id)))
    if session_ids:
        db.execute(delete(AIUsageLog).where(AIUsageLog.session_id.in_(session_ids)))
        db.execute(delete(CoachingMessage).where(CoachingMessage.session_id.in_(session_ids)))
        db.execute(delete(CoachingSession).where(CoachingSession.user_id == user_id))
    db.execute(delete(Entitlement).where(Entitlement.user_id == user_id))
    db.execute(delete(AnalyticsEvent).where(AnalyticsEvent.user_id == user_id))
    user = db.get(User, user_id)
    if user:
        db.execute(delete(MagicLinkToken).where(MagicLinkToken.email == user.email))
        user.email = f"deleted-{user_id}@anonymized.invalid"
        user.privacy_consent_at = None
        user.ai_disclosure_consent_at = None
        user.analytics_consent_at = None
    db.commit()