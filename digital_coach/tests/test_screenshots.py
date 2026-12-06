import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import Entitlement
from app.services.auth import sign_session
from app.services.coaching import start_session
from app.services.payments import create_checkout_order

SCREENSHOT_DIR = Path(
    os.environ.get("DIGITAL_COACH_SCREENSHOTS", "/opt/cursor/artifacts/digital_coach_screenshots")
)


@pytest.mark.e2e
def test_capture_required_screens(auth_client, db_session, user):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    user.privacy_consent_at = user.privacy_consent_at or datetime.now(timezone.utc)
    db_session.commit()
    order = create_checkout_order(db_session, user, "professional", source_type="card", token="tok_test")
    ent = db_session.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    session = start_session(db_session, user, ent)

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    routes = [
        ("/", "landing"),
        ("/modes", "modes"),
        ("/sign-in", "sign_in"),
        ("/payments/checkout/professional", "checkout"),
        (f"/payments/confirmation/{order.id}", "payment_confirmation"),
        (f"/coach/{session.id}", "coach"),
        (f"/coach/{session.id}/summary", "summary"),
        ("/account", "account"),
    ]
    widths = {"mobile": 390, "desktop": 1280}

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width_name, width in widths.items():
            context = browser.new_context(viewport={"width": width, "height": 900})
            page = context.new_page()
            for path, label in routes:
                resp = auth_client.get(path)
                assert resp.status_code == 200, path
                page.set_content(resp.text, wait_until="load")
                page.screenshot(path=str(SCREENSHOT_DIR / f"{label}_{width_name}.png"), full_page=True)
            context.close()
        browser.close()

    assert len(list(SCREENSHOT_DIR.glob("*.png"))) >= 16