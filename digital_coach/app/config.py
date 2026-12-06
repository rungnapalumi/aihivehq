from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_APP_ENVS = frozenset({"development", "test", "staging", "production"})
DEV_APP_ENVS = frozenset({"development", "dev", "test"})
SECURE_APP_ENVS = frozenset({"production", "staging"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str
    secret_key: str = "dev-insecure-change-me"
    database_url: str = "postgresql+psycopg://coach:coach@localhost:5432/digital_coach"
    public_base_url: str = "http://127.0.0.1:8000"

    session_max_age_seconds: int = 60 * 60 * 24 * 7
    cookie_secure: bool = False
    csrf_protect: bool = True

    email_sender: str = "file"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = "noreply@example.com"
    resend_api_key: str = ""

    auth_rate_limit_per_hour: int = 10
    auth_rate_limit_per_account_per_hour: int = 10
    auth_rate_limit_per_ip_per_hour: int = 10

    moderation_timeout_seconds: float = 2.0
    moderation_model: str = "omni-moderation-latest"

    summary_context_max_chars: int = 40000

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    ai_provider: str = "mock"
    ai_request_timeout_seconds: float = 30.0
    ai_max_retries: int = 2
    openai_max_sdk_retries: int = 0

    ai_max_input_chars: int = 1200
    ai_max_reply_tokens: int = 450
    ai_max_summary_tokens: int = 900

    ai_session_spend_limit_usd: float = 0.10
    ai_daily_spend_limit_usd: float = 1.00
    ai_monthly_spend_limit_usd: float = 10.00
    ai_cumulative_cap_usd: float = 10.00

    spend_reservation_ttl_seconds: int = 300

    product_price_thb: int = 29
    product_messages: int = 20
    product_price_satang: int = 2900

    omise_public_key: str = ""
    omise_secret_key: str = ""
    omise_api_version: str = "2019-05-29"
    payment_provider: str = "omise_mock"
    allow_dev_payment_simulation: bool = True

    ga4_measurement_id: str = ""
    gsc_verification: str = ""
    analytics_enabled: bool = False

    conversation_retention_days: int = 90
    message_encryption_key: str = ""

    admin_emails: str = "ceo@example.com"

    fee_promptpay_rate: float = 0.0165
    fee_card_rate: float = 0.0365

    annual_revenue_ceiling_thb: float = 24000.0

    use_create_all_bootstrap: bool = False

    def is_dev_env(self) -> bool:
        return self.app_env in DEV_APP_ENVS

    def is_secure_env(self) -> bool:
        return self.app_env in SECURE_APP_ENVS

    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    def show_mock_banner(self) -> bool:
        if self.is_secure_env():
            return False
        return self.ai_provider == "mock" or self.payment_provider == "omise_mock"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()