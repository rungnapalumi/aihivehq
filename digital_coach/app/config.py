from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    secret_key: str = "dev-insecure-change-me"
    database_url: str = "postgresql+psycopg://coach:coach@localhost:5432/digital_coach"
    public_base_url: str = "http://127.0.0.1:8000"

    email_sender: str = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = "noreply@example.com"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    ai_provider: str = "mock"

    ai_max_input_chars: int = 1200
    ai_max_reply_tokens: int = 450
    ai_max_summary_tokens: int = 900

    ai_session_spend_limit_usd: float = 0.10
    ai_daily_spend_limit_usd: float = 1.00
    ai_monthly_spend_limit_usd: float = 10.00
    ai_cumulative_cap_usd: float = 10.00

    product_price_thb: int = 29
    product_messages: int = 20

    omise_public_key: str = ""
    omise_secret_key: str = ""
    omise_api_version: str = "2019-05-29"
    payment_provider: str = "omise_mock"

    ga4_measurement_id: str = ""
    gsc_verification: str = ""
    analytics_enabled: bool = False

    conversation_retention_days: int = 90

    admin_emails: str = "ceo@example.com"

    fee_promptpay_rate: float = 0.0165
    fee_card_rate: float = 0.0365

    annual_revenue_ceiling_thb: float = 24000.0

    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()