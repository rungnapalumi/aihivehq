import pytest

from app.startup_checks import ConfigurationError, validate_settings


def _reload_settings(monkeypatch, **env):
    for k, v in env.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    from app.config import get_settings

    get_settings.cache_clear()
    return get_settings()


def test_unknown_app_env_rejected(monkeypatch):
    _reload_settings(monkeypatch, APP_ENV="prod")
    import app.startup_checks as sc

    with pytest.raises(ConfigurationError, match="unknown APP_ENV"):
        sc.validate_settings()


def test_staging_requires_secure_config(monkeypatch):
    _reload_settings(
        monkeypatch,
        APP_ENV="staging",
        SECRET_KEY="short",
        AI_PROVIDER="mock",
        PAYMENT_PROVIDER="omise_mock",
    )
    import app.startup_checks as sc

    with pytest.raises(ConfigurationError):
        sc.validate_settings()


def test_dev_allows_mocks(monkeypatch):
    _reload_settings(
        monkeypatch,
        APP_ENV="development",
        SECRET_KEY="dev-insecure",
        AI_PROVIDER="mock",
        PAYMENT_PROVIDER="omise_mock",
    )
    import app.startup_checks as sc

    sc.validate_settings()