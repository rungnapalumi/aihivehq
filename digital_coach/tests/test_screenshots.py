import os
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import Entitlement
from app.paths import STATIC_DIR
from app.services.coaching import start_session
from app.services.payments import create_checkout_order
from tests.conftest import grant_consent

SCREENSHOT_DIR = Path(os.environ.get("DIGITAL_COACH_SCREENSHOTS", "/opt/cursor/artifacts/stage26_screenshots"))


@pytest.mark.e2e
def test_capture_required_screens(auth_client, db_session, user):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    grant_consent(user, db_session)
    order = create_checkout_order(db_session, user, "professional", source_type="promptpay")
    from app.services.payments import simulate_mock_payment

    simulate_mock_payment(db_session, order.id, user.id)
    ent = db_session.scalar(select(Entitlement).where(Entitlement.payment_order_id == order.id))
    session = start_session(db_session, user, ent)

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    routes = [
        ("/", "landing"),
        ("/modes", "modes"),
        ("/sign-in", "sign_in"),
        ("/disclosures", "disclosures"),
        ("/consent", "consent"),
        ("/payments/checkout/professional", "checkout"),
        (f"/payments/promptpay/{order.id}", "checkout_promptpay"),
        (f"/payments/confirmation/{order.id}", "payment_confirmation"),
        (f"/coach/{session.id}", "coach"),
        (f"/coach/{session.id}?error=ai", "coach_ai_error"),
        (f"/coach/{session.id}/summary", "summary"),
        ("/account", "account"),
        (f"/coach/{session.id}/feedback", "feedback"),
    ]
    widths = {"mobile": 390, "desktop": 1280}

    theme_css = (STATIC_DIR / "css" / "theme.css").read_text(encoding="utf-8")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width_name, width in widths.items():
            context = browser.new_context(viewport={"width": width, "height": 900})
            page = context.new_page()
            for path, label in routes:
                resp = auth_client.get(path)
                assert resp.status_code == 200, path
                html = resp.text.replace("</head>", f"<style>{theme_css}</style></head>", 1)
                page.set_content(html, wait_until="load")
                brand_color = page.evaluate(
                    "() => getComputedStyle(document.querySelector('.brand')||document.body).color"
                )
                assert "rgb" in brand_color, f"unstyled page for {path}"
                page.screenshot(path=str(SCREENSHOT_DIR / f"{label}_{width_name}.png"), full_page=True)
            context.close()
        browser.close()

    assert len(list(SCREENSHOT_DIR.glob("*.png"))) >= len(routes) * 2