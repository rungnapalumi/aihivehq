import asyncio
import threading

from sqlalchemy.orm import sessionmaker

from app.database import engine
from app.models import User
from app.services.ai_provider import MockAIProvider, get_ai_provider
from app.services.coaching import process_user_message, start_session
from tests.conftest import paid_entitlement_for

import app.services.ai_provider as ai_mod


class SlowMockAIProvider(MockAIProvider):
    async def coach_reply(self, system_prompt, user_message, history):
        await asyncio.sleep(0.35)
        return await super().coach_reply(system_prompt, user_message, history)


def test_two_customers_not_serialized_during_ai_call(db_session):
    original = ai_mod.get_ai_provider
    ai_mod.get_ai_provider = lambda: SlowMockAIProvider()  # type: ignore[assignment]
    Session = sessionmaker(bind=engine)
    try:
        u1 = User(email="c1@example.com", locale="en")
        u2 = User(email="c2@example.com", locale="en")
        db_session.add_all([u1, u2])
        db_session.commit()
        e1 = paid_entitlement_for(db_session, u1)
        e2 = paid_entitlement_for(db_session, u2)
        s1 = start_session(db_session, u1, e1)
        s2 = start_session(db_session, u2, e2)
        barrier = threading.Barrier(2)
        timing: list[float] = []

        def worker(user, session, key):
            import time

            barrier.wait()
            t0 = time.monotonic()
            local = Session()
            sess = local.get(type(session), session.id)
            asyncio.run(process_user_message(local, sess, "hello parallel", key))
            timing.append(time.monotonic() - t0)
            local.close()

        t_a = threading.Thread(target=worker, args=(u1, s1, "pa"))
        t_b = threading.Thread(target=worker, args=(u2, s2, "pb"))
        t_a.start()
        t_b.start()
        t_a.join()
        t_b.join()
        assert len(timing) == 2
        # Serialized calls would exceed ~0.7s wall for two sleeps; parallel should be closer to one sleep.
        assert max(timing) < 0.65
    finally:
        ai_mod.get_ai_provider = original