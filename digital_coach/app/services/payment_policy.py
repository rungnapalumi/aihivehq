"""Payment grant policy (environment matrix, C-5 / H2)."""
from __future__ import annotations

from app.config import settings
from app.services.payment_provider import ChargeResult


class PaymentPolicyError(Exception):
    pass


def omise_key_kind(secret: str) -> str:
    if secret.startswith("skey_live_"):
        return "live"
    if secret.startswith("skey_test_"):
        return "test"
    return "other"


def credential_allowed_for_env() -> bool:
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


def _livemode_state(charge: ChargeResult) -> str | None:
    """Return 'live', 'test', or None if missing/unknown."""
    if charge.is_test is True:
        return "test"
    if charge.is_test is False:
        return "live"
    return None


def charge_livemode_matches_env(charge: ChargeResult) -> bool:
    lm = _livemode_state(charge)
    if settings.app_env == "production":
        return lm == "live"
    return lm == "test"


def validate_charge_integrity(charge: ChargeResult, *, external_order_id: str) -> None:
    if not credential_allowed_for_env():
        raise PaymentPolicyError("credential_env_mismatch")
    if not external_order_id:
        raise PaymentPolicyError("order_reference_missing")
    md = charge.metadata_order_id
    if not md:
        raise PaymentPolicyError("order_reference_missing")
    if md != external_order_id:
        raise PaymentPolicyError("order_reference_mismatch")
    if charge.amount_satang != settings.product_price_satang:
        raise PaymentPolicyError("amount_mismatch")
    if (charge.currency or "THB").upper() != "THB":
        raise PaymentPolicyError("currency_mismatch")
    src = getattr(charge, "source_type", None) or "promptpay"
    if src == "card":
        raise PaymentPolicyError("method_not_allowed")
    if charge.paid and charge.status in ("failed", "expired", "cancelled"):
        raise PaymentPolicyError("paid_status_inconsistent")
    if charge.status in ("failed", "expired", "cancelled", "pending") and charge.paid:
        if charge.status == "failed":
            raise PaymentPolicyError("paid_status_inconsistent")


def should_grant_entitlement(charge: ChargeResult, *, external_order_id: str) -> bool:
    if settings.payment_provider == "omise_mock":
        if not settings.is_dev_env() or not charge.paid:
            return False
        lm = _livemode_state(charge)
        if lm is not None and not charge_livemode_matches_env(charge):
            return False
        return True
    if not credential_allowed_for_env():
        return False
    try:
        validate_charge_integrity(charge, external_order_id=external_order_id)
    except PaymentPolicyError:
        return False
    if not charge.paid or charge.status != "successful":
        return False
    lm = _livemode_state(charge)
    if lm is None:
        return False
    return charge_livemode_matches_env(charge)