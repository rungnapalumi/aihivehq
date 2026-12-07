import pytest

from app.modes import mode_slugs


@pytest.mark.parametrize("mode_slug", mode_slugs())
def test_checkout_page_renders_per_mode(auth_client, mode_slug):
    resp = auth_client.get(f"/payments/checkout/{mode_slug}")
    assert resp.status_code == 200
    assert mode_slug.encode() in resp.content or b"THB" in resp.content