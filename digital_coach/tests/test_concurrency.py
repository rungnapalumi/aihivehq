import asyncio
import threading

from sqlalchemy.orm import sessionmaker

from app.database import engine
from app.models import Entitlement, PaymentOrder, PaymentStatus, User
from app.services.coaching import CoachingError, process_user_message, start_session


def test_concurrent_messages_respect_allowance():
    Session = sessionmaker(bind=engine)
    db = Session()
    user = User(email="conc@example.com", locale="en")
    db.add(user)
    db.flush()
    order = PaymentOrder(
        user_id=user.id,
        external_order_id="ord_conc_1",
        amount_satang=2900,
        mode_slug="professional",
        status=PaymentStatus.successful,
        is_test=True,
    )
    db.add(order)
    db.flush()
    ent = Entitlement(
        user_id=user.id,
        payment_order_id=order.id,
        messages_total=2,
        messages_remaining=2,
        mode_slug="professional",
    )
    db.add(ent)
    db.commit()
    session = start_session(db, user, ent)
    session_id = session.id
    ent_id = ent.id

    barrier = threading.Barrier(3)
    results = []

    def worker(key: str):
        barrier.wait()
        local = Session()
        try:
            from app.models import CoachingSession

            s = local.get(CoachingSession, session_id)
            asyncio.run(process_user_message(local, s, "hello", key))
            results.append("ok")
        except CoachingError:
            results.append("denied")
        finally:
            local.close()

    threads = [threading.Thread(target=worker, args=(f"c{i}",)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    final = Session()
    ent_final = final.get(Entitlement, ent_id)
    assert ent_final.messages_remaining == 0
    assert results.count("ok") == 2
    assert results.count("denied") == 1
    final.close()
    db.close()