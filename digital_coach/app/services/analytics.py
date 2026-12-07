import uuid

from sqlalchemy.orm import Session

from app.config import settings
from app.models import AnalyticsEvent, User

CHANNELS = ("personal_network", "facebook_linkedin", "orienteering_blog", "organic_search")


def track_event(
    db: Session,
    event_name: str,
    *,
    user_id: uuid.UUID | None = None,
    properties: dict | None = None,
    utm_channel: str | None = None,
) -> None:
    safe_props = {}
    for k, v in (properties or {}).items():
        if k.lower() in {"message", "conversation", "card", "pan", "email", "body", "text"}:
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


def ga4_snippet_for_user(user: User | None) -> str:
    if not settings.analytics_enabled or not settings.ga4_measurement_id:
        return ""
    if not user or not user.analytics_consent_at:
        return ""
    mid = settings.ga4_measurement_id
    return (
        f'<script async src="https://www.googletagmanager.com/gtag/js?id={mid}"></script>'
        f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}"
        f"gtag('js',new Date());gtag('config','{mid}');</script>"
    )