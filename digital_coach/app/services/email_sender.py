import logging
from abc import ABC, abstractmethod

from app.config import settings

logger = logging.getLogger("digital_coach.email")


class EmailSender(ABC):
    @abstractmethod
    def send_magic_link(self, email: str, link: str) -> None:
        pass


class ConsoleEmailSender(EmailSender):
    def send_magic_link(self, email: str, link: str) -> None:
        logger.info("Magic link for %s: %s", email, link)


def get_email_sender() -> EmailSender:
    if settings.email_sender == "smtp" and settings.smtp_host:
        from app.services.smtp_email import SMTPEmailSender

        return SMTPEmailSender()
    return ConsoleEmailSender()