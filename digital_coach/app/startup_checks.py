from app.config import ALLOWED_APP_ENVS, DEV_APP_ENVS, SECURE_APP_ENVS
from app.services.payment_policy import credential_allowed_for_env, omise_key_kind


class ConfigurationError(Exception):
    pass


def validate_settings() -> None:
    from app.config import get_settings

    settings = get_settings()
    if settings.app_env not in ALLOWED_APP_ENVS:
        raise ConfigurationError(f"unknown APP_ENV '{settings.app_env}'")

    if settings.payment_provider == "omise" and settings.omise_secret_key:
        kind = omise_key_kind(settings.omise_secret_key)
        if settings.app_env == "production" and kind != "live":
            raise ConfigurationError("production requires live Omise secret key")
        if settings.app_env in ("staging", "development", "test") and kind == "live":
            raise ConfigurationError("live Omise secret key not allowed in this environment")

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
        if not credential_allowed_for_env():
            raise ConfigurationError("secure env payment credential mismatch")

    if settings.app_env not in DEV_APP_ENVS and settings.allow_dev_payment_simulation:
        raise ConfigurationError("payment simulation only allowed in dev/test envs")

    if settings.app_env == "development" and settings.public_base_url.strip().lower().startswith("https://"):
        if settings.payment_provider == "omise_mock" or settings.allow_dev_payment_simulation:
            raise ConfigurationError("development with public HTTPS URL forbids mock payments and simulation")