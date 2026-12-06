from app.models import User
from app.services.auth import create_or_get_user, issue_magic_link
from app.services.coaching import start_session
from tests.conftest import csrf_for_user, paid_entitlement_for


def test_users_cannot_access_other_sessions(auth_client, db_session, user):
    other = User(email="other@example.com", locale="en")
    db_session.add(other)
    db_session.commit()
    ent = paid_entitlement_for(db_session, other)
    session = start_session(db_session, other, ent)
    resp = auth_client.get(f"/coach/{session.id}")
    assert resp.status_code == 404


def test_start_coaching_requires_post(auth_client, db_session, user):
    from tests.conftest import grant_consent

    grant_consent(user, db_session)
    ent = paid_entitlement_for(db_session, user)
    resp = auth_client.get(f"/sessions/start/{ent.id}", follow_redirects=False)
    assert resp.status_code == 405
    resp2 = auth_client.post(
        f"/sessions/start/{ent.id}",
        data={"csrf_token": csrf_for_user(user)},
        follow_redirects=False,
    )
    assert resp2.status_code == 303


def test_magic_link_roundtrip(db_session):
    issue_magic_link(db_session, "magic@example.com")
    user = create_or_get_user(db_session, "magic@example.com")
    assert user.email == "magic@example.com"