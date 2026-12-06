from datetime import datetime, timedelta, timezone

from app.models import AIUsageLog, CoachingMessage, CoachingSession, MessageStatus, User
from app.services.coaching import start_session
from app.services.encryption import encrypt_text
from app.services.retention import purge_old_conversations
from tests.conftest import paid_entitlement_for


def test_retention_deletes_ai_usage_without_fk_error(db_session):
    user = User(email="ret@example.com", locale="en")
    db_session.add(user)
    db_session.commit()
    ent = paid_entitlement_for(db_session, user)
    session = start_session(db_session, user, ent)
    db_session.add(
        CoachingMessage(
            session_id=session.id,
            idempotency_key="r1",
            role="user",
            user_text=encrypt_text("hello"),
            assistant_text=encrypt_text("hi"),
            status=MessageStatus.processed,
        )
    )
    db_session.add(
        AIUsageLog(
            session_id=session.id,
            call_type="coach_reply",
            model="mock",
            prompt_tokens=1,
            completion_tokens=1,
            estimated_cost_usd=0.001,
        )
    )
    session_id = session.id
    session.updated_at = datetime.now(timezone.utc) - timedelta(days=120)
    db_session.commit()
    purged = purge_old_conversations(db_session)
    assert purged == 1
    assert db_session.get(CoachingSession, session_id) is None