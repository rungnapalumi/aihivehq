from app.config import DEV_APP_ENVS, SECURE_APP_ENVS


class ConfigurationError(Exception):
    pass


def validate_settings() -> None:
    from app.config import get_settings

    settings = get_settings()
    allowed = DEV_APP_ENVS | SECURE_APP_ENVS
    if settings.app_env not in allowed:
        raise ConfigurationError(f"unknown APP_ENV '{settings.app_env}'")

    if settings.is_secure_env():
        if len(settings.secret_key) < 32 or settings.secret_key.startswith("dev-"):
            raise ConfigurationError("secure env requires strong SECRET_KEY")
        if settings.ai_provider in ("mock", "") or settings.payment_provider in ("omise_mock", ""):
            raise ConfigurationError("secure env forbids mock AI/payments")
        if settings.email_sender in ("console", "file", ""):
            raise ConfigurationError("secure env requires smtp/resend email")
        if settings.admin_emails.strip().lower() in ("", "ceo@example.com"):
            raise ConfigurationError("secure env requires ADMIN_EMAILS")
        if not settings.omise_secret_key or not settings.openai_api_key:
            raise ConfigurationError("secure env requires OMISE_SECRET_KEY and OPENAI_API_KEY")
        if settings.allow_dev_payment_simulation:
            raise ConfigurationError("secure env forbids payment simulation")
        if not settings.message_encryption_key:
            raise ConfigurationError("secure env requires MESSAGE_ENCRYPTION_KEY")

    if settings.app_env not in DEV_APP_ENVS and settings.allow_dev_payment_simulation:
        if not settings.is_dev_env():
            raise ConfigurationError("payment simulation only allowed in dev/test envs")