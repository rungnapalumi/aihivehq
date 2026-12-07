"""
AIHive Coach Configuration
Manages environment variables and app settings
"""
import os
from typing import Optional
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Application configuration"""

    # AI Provider Settings
    OPENAI_API_KEY: Optional[str] = os.getenv("OPENAI_API_KEY")
    # Primary / fallback — gpt-6 family only (allowlist enforced in openai_helper)
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-6-luna")
    OPENAI_FALLBACK_MODEL: str = os.getenv("OPENAI_FALLBACK_MODEL", "gpt-6.1-terra")
    OPENAI_API_BASE: Optional[str] = os.getenv("OPENAI_API_BASE")  # For compatible APIs
    OPENAI_TIMEOUT_SECONDS: float = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "30"))
    OPENAI_MAX_RETRIES: int = int(os.getenv("OPENAI_MAX_RETRIES", "2"))
    OPENAI_REASONING_EFFORT: str = os.getenv("OPENAI_REASONING_EFFORT", "none")
    FX_THB_PER_USD: float = float(os.getenv("FX_THB_PER_USD", "34.0"))

    # App Settings
    APP_ENV: str = os.getenv("APP_ENV", "development")
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "aihive_coach.db")
    # max_completion_tokens sent to the API (legacy env name MAX_TOKENS preserved)
    MAX_TOKENS: int = int(os.getenv("MAX_TOKENS", "2000"))
    TEMPERATURE: float = float(os.getenv("TEMPERATURE", "0.7"))
    # Spend-tracking reference for terra FALLBACK gating (USD).
    # Developer/Finance also hard-stop primary at this ceiling (existed on main).
    # Coach/Tutor use it only to compute remaining_budget for fallback — not to
    # hard-stop primary luna (DEF-07). Do not raise without CEO approval.
    SESSION_COST_LIMIT_USD: float = float(os.getenv("SESSION_COST_LIMIT_USD", "0.05"))

    # Feature Flags
    # Demo is opt-in via ENABLE_DEMO_MODE=true, or auto when no API key is set.
    # Production API failures must NOT silently switch to scripted demo replies.
    _DEMO_FLAG: str = os.getenv("ENABLE_DEMO_MODE", "auto").lower()
    ENABLE_DEMO_MODE: bool = _DEMO_FLAG in ["true", "auto"]
    DEMO_EXPLICIT: bool = _DEMO_FLAG == "true"
    LOG_API_USAGE: bool = os.getenv("LOG_API_USAGE", "true").lower() == "true"

    # Crisis Resources
    THAILAND_MENTAL_HEALTH_HOTLINE: str = "1323"
    INTERNATIONAL_CRISIS_TEXT: str = "Crisis Text Line (US): Text HOME to 741741"

    @classmethod
    def is_demo_mode(cls) -> bool:
        """
        Explicit demo (ENABLE_DEMO_MODE=true) or auto when no API key.
        Never used as a silent fallback after an API failure when a key is present.
        """
        if cls._DEMO_FLAG == "false":
            return False
        if cls._DEMO_FLAG == "true":
            return True
        # auto: demo only when no API key (labelled in UI)
        if cls.OPENAI_API_KEY:
            return False
        return True

    @classmethod
    def get_model_info(cls) -> str:
        """Return human-readable model info"""
        if cls.is_demo_mode():
            return "Demo Mode (Scripted Responses)"
        return f"{cls.OPENAI_MODEL} (fallback: {cls.OPENAI_FALLBACK_MODEL})"


config = Config()
