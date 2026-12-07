from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.config import settings
from app.models import AIUsageLog, CoachingMessage, CoachingSession, SpendReservation


def purge_old_conversations(db) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.conversation_retention_days)
    old_sessions = list(db.scalars(select(CoachingSession.id).where(CoachingSession.updated_at < cutoff)))
    if not old_sessions:
        return 0
    db.execute(delete(AIUsageLog).where(AIUsageLog.session_id.in_(old_sessions)))
    db.execute(delete(SpendReservation).where(SpendReservation.session_id.in_(old_sessions)))
    db.execute(delete(CoachingMessage).where(CoachingMessage.session_id.in_(old_sessions)))
    db.execute(delete(CoachingSession).where(CoachingSession.id.in_(old_sessions)))
    db.commit()
    return len(old_sessions)