"""Payment grant policy (environment matrix, C-5 / H2)."""
from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.services.payment_provider import ChargeResult


def _settings():
    return get_settings()


class PaymentPolicyError(Exception):
    pass


def omise_key_kind(secret: str) -> str:
    if secret.startswith("skey_live_"):
        return "live"
    if secret.startswith("skey_test_"):
        return "test"
    return "other"


def credential_allowed_for_env() -> bool:
    settings = _settings()
    if settings.payment_provider == "omise_mock":
        return settings.is_dev_env()
    key = settings.omise_secret_key or ""
    kind = omise_key_kind(key)
    if settings.app_env == "production":
        return kind == "live"
    if settings.app_env == "staging":
        return kind == "test"
    if settings.is_dev_env():
        return kind == "test"
    return False


def parse_livemode_value(raw: Any) -> bool | None:
    """Return is_test (True=test, False=live). None if missing/invalid."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        return not raw
    if isinstance(raw, (int, float)):
        return not bool(raw)
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low in ("true", "1", "yes"):
            return False
        if low in ("false", "0", "no"):
            return True
        return None
    return None


def parse_paid_value(raw: Any, status: str) -> bool:
    if raw is True:
        return True
    if raw is False or raw is None:
        return False
    return False


def _livemode_state(charge: ChargeResult) -> str | None:
    if charge.is_test is True:
        return "test"
    if charge.is_test is False:
        return "live"
    return None


def charge_livemode_matches_env(charge: ChargeResult) -> bool:
    settings = _settings()
    lm = _livemode_state(charge)
    if settings.app_env == "production":
        return lm == "live"
    return lm == "test"


def validate_charge_integrity(charge: ChargeResult, *, external_order_id: str) -> None:
    settings = _settings()
    if not credential_allowed_for_env():
        raise PaymentPolicyError("credential_env_mismatch")
    if not external_order_id:
        raise PaymentPolicyError("order_reference_missing")
    md = charge.metadata_order_id
    if not md:
        raise PaymentPolicyError("order_reference_missing")
    if md != external_order_id:
        raise PaymentPolicyError("order_reference_mismatch")
    if charge.amount_satang is None or charge.amount_satang != settings.product_price_satang:
        raise PaymentPolicyError("amount_mismatch")
    if not charge.currency or charge.currency.upper() != "THB":
        raise PaymentPolicyError("currency_mismatch")
    if charge.is_test is None:
        raise PaymentPolicyError("livemode_missing")
    src = charge.source_type
    if src != "promptpay":
        raise PaymentPolicyError("method_not_allowed")
    if charge.paid is not True:
        raise PaymentPolicyError("not_paid")
    if charge.status != "successful":
        raise PaymentPolicyError("status_not_successful")
    if charge.paid and charge.status in ("failed", "expired", "cancelled"):
        raise PaymentPolicyError("paid_status_inconsistent")
    if not charge_livemode_matches_env(charge):
        raise PaymentPolicyError("livemode_mismatch")


def should_grant_entitlement(charge: ChargeResult, *, external_order_id: str) -> bool:
    settings = _settings()
    if settings.payment_provider == "omise_mock":
        if not settings.is_dev_env() or charge.paid is not True:
            return False
        lm = _livemode_state(charge)
        if lm is None:
            return False
        if not charge_livemode_matches_env(charge):
            return False
        if charge.source_type != "promptpay":
            return False
        return True
    if not credential_allowed_for_env():
        return False
    try:
        validate_charge_integrity(charge, external_order_id=external_order_id)
    except PaymentPolicyError:
        return False
    return True