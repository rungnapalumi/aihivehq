class ConfigurationError(Exception):
    pass


def validate_settings() -> None:
    from app.config import get_settings

    settings = get_settings()
    if settings.app_env != "production":
        return

    if len(settings.secret_key) < 32 or settings.secret_key.startswith("dev-"):
        raise ConfigurationError("production requires a strong SECRET_KEY")

    if settings.ai_provider in ("mock", "") or settings.payment_provider in ("omise_mock", ""):
        raise ConfigurationError("production forbids mock AI and mock payments")

    if settings.email_sender in ("console", "file", ""):
        raise ConfigurationError("production requires a real email sender (smtp/resend)")

    if settings.admin_emails.strip().lower() in ("", "ceo@example.com"):
        raise ConfigurationError("production requires ADMIN_EMAILS to be explicitly set")

    if not settings.omise_secret_key or not settings.openai_api_key:
        raise ConfigurationError("production requires OMISE_SECRET_KEY and OPENAI_API_KEY")

    if not settings.message_encryption_key:
        raise ConfigurationError("production requires MESSAGE_ENCRYPTION_KEY for conversation encryption")