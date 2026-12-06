import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.paths import LOCAL_DATA_DIR

logger = logging.getLogger("digital_coach.email")


class EmailSender(ABC):
    @abstractmethod
    def send_magic_link(self, email: str, link: str) -> None:
        pass


class FileEmailSender(EmailSender):
    """Secure dev/test backend: writes messages to a gitignored local directory."""

    def __init__(self):
        self.outbox = LOCAL_DATA_DIR / "email_outbox"
        self.outbox.mkdir(parents=True, exist_ok=True)

    def send_magic_link(self, email: str, link: str) -> None:
        payload = {
            "to": email,
            "type": "magic_link",
            "link": link,
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }
        fname = self.outbox / f"{datetime.now(timezone.utc).timestamp()}_{email.replace('@', '_at_')}.json"
        fname.write_text(json.dumps(payload), encoding="utf-8")
        logger.info("Magic link queued in local outbox for %s", email)


class ConsoleEmailSender(EmailSender):
    def send_magic_link(self, email: str, link: str) -> None:
        logger.info("Magic link for %s: %s", email, link)


class SMTPEmailSender(EmailSender):
    def send_magic_link(self, email: str, link: str) -> None:
        import smtplib
        from email.message import EmailMessage

        msg = EmailMessage()
        msg["Subject"] = "AIHive Digital Coach sign-in"
        msg["From"] = settings.email_from
        msg["To"] = email
        msg.set_content(f"Sign in: {link}")
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)


class ResendEmailSender(EmailSender):
    """Adapter stub — requires RESEND_API_KEY in Stage 3."""

    def send_magic_link(self, email: str, link: str) -> None:
        if not settings.resend_api_key:
            raise RuntimeError("RESEND_API_KEY not configured")
        import httpx

        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={
                "from": settings.email_from,
                "to": [email],
                "subject": "AIHive Digital Coach sign-in",
                "html": f"<p><a href='{link}'>Sign in</a></p>",
            },
            timeout=20.0,
        )
        if resp.status_code >= 300:
            raise RuntimeError(f"resend send failed status={resp.status_code}")


def get_email_sender() -> EmailSender:
    if settings.is_secure_env() and settings.email_sender in ("console", "file"):
        raise RuntimeError("production forbids console/file email")
    sender = settings.email_sender.lower()
    if sender == "smtp":
        return SMTPEmailSender()
    if sender == "resend":
        return ResendEmailSender()
    if sender == "console":
        return ConsoleEmailSender()
    return FileEmailSender()