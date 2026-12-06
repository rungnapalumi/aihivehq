import pytest

from app.startup_checks import ConfigurationError, validate_settings


def test_production_fail_closed(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "short")
    from app.config import get_settings
    import app.startup_checks as sc

    get_settings.cache_clear()
    with pytest.raises(ConfigurationError):
        sc.validate_settings()
    get_settings.cache_clear()
    monkeypatch.delenv("APP_ENV", raising=False)