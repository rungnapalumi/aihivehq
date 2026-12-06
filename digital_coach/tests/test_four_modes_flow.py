import pytest

from app.modes import mode_slugs


@pytest.mark.parametrize("mode_slug", mode_slugs())
def test_checkout_page_renders_per_mode(auth_client, db_session, user, mode_slug):
    from datetime import datetime, timezone

    user.privacy_consent_at = datetime.now(timezone.utc)
    db_session.commit()
    resp = auth_client.get(f"/payments/checkout/{mode_slug}")
    assert resp.status_code == 200
    assert mode_slug.encode() in resp.content or b"THB" in resp.content