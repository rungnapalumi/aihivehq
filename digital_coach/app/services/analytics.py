import uuid

from sqlalchemy.orm import Session

from app.config import settings
from app.models import AnalyticsEvent

CHANNELS = ("personal_network", "facebook_linkedin", "orienteering_blog", "organic_search")


def track_event(
    db: Session,
    event_name: str,
    *,
    user_id: uuid.UUID | None = None,
    properties: dict | None = None,
    utm_channel: str | None = None,
) -> None:
    if not settings.analytics_enabled:
        # Still store private CEO metrics locally
        pass
    safe_props = {}
    for k, v in (properties or {}).items():
        if k.lower() in {"message", "conversation", "card", "pan", "email"}:
            continue
        safe_props[k] = v
    db.add(
        AnalyticsEvent(
            user_id=user_id,
            event_name=event_name,
            properties=safe_props or None,
            utm_channel=utm_channel,
        )
    )
    db.commit()


def ga4_snippet() -> str:
    if not settings.analytics_enabled or not settings.ga4_measurement_id:
        return ""
    mid = settings.ga4_measurement_id
    return f"""<!-- GA4 hook (disabled IDs in Stage 2) -->
<script async src=\"https://www.googletagmanager.com/gtag/js?id={mid}\"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{mid}');</script>"""