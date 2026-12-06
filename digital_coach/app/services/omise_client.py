import base64
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from app.config import settings
from app.services.payment_policy import (
    credential_allowed_for_env,
    omise_key_kind,
    parse_livemode_value,
    parse_paid_value,
)
from app.services.payment_provider import ChargeRequest, ChargeResult, PaymentProvider


class OmiseCredentialError(RuntimeError):
    pass


def _assert_omise_credentials_allowed() -> None:
    key = settings.omise_secret_key or ""
    if not key:
        raise OmiseCredentialError("missing_omise_secret_key")
    if settings.app_env != "production" and omise_key_kind(key) == "live":
        raise OmiseCredentialError("live_omise_key_not_allowed")
    if not credential_allowed_for_env():
        raise OmiseCredentialError("payment_credential_env_mismatch")


@dataclass
class MockChargeStore:
    charges: dict[str, ChargeResult]


_MOCK_STORE = MockChargeStore(charges={})


def _mock_qr_data_uri(order_id: str, charge_id: str) -> str:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="240" height="240">'
        f'<rect width="100%" height="100%" fill="#fff"/>'
        f'<text x="12" y="120" font-size="10">MOCK PromptPay QR</text>'
        f'<text x="12" y="140" font-size="8">{quote(charge_id)[:30]}</text></svg>'
    )
    b64 = base64.b64encode(svg.encode()).decode()
    return f"data:image/svg+xml;base64,{b64}"


class OmiseMockProvider(PaymentProvider):
    def create_charge(self, req: ChargeRequest) -> ChargeResult:
        charge_id = f"chrg_test_{req.order_id[-12:]}"
        paid = req.source_type == "card" and req.token is not None
        qr = None if paid else _mock_qr_data_uri(req.order_id, charge_id)
        result = ChargeResult(
            charge_id=charge_id,
            status="successful" if paid else "pending",
            authorize_uri=None if paid else f"https://pay.omise.co/promptpay/{charge_id}",
            qr_image_uri=qr,
            paid=paid,
            is_test=True,
            amount_satang=req.amount_satang,
            currency=req.currency,
            metadata_order_id=req.order_id,
            source_type=req.source_type,
        )
        _MOCK_STORE.charges[charge_id] = result
        return result

    def retrieve_charge(self, charge_id: str) -> ChargeResult:
        if charge_id not in _MOCK_STORE.charges:
            return ChargeResult(
                charge_id=charge_id,
                status="failed",
                paid=False,
                is_test=True,
                amount_satang=settings.product_price_satang,
                currency="THB",
            )
        return _MOCK_STORE.charges[charge_id]

    @staticmethod
    def simulate_paid(charge_id: str, order) -> None:
        if charge_id in _MOCK_STORE.charges:
            prev = _MOCK_STORE.charges[charge_id]
            _MOCK_STORE.charges[charge_id] = ChargeResult(
                charge_id=charge_id,
                status="successful",
                paid=True,
                is_test=True,
                qr_image_uri=prev.qr_image_uri,
                amount_satang=order.amount_satang,
                currency=order.currency,
                metadata_order_id=order.external_order_id,
                source_type=prev.source_type or "promptpay",
            )


class OmiseLiveProvider(PaymentProvider):
    def __init__(self):
        self.base = "https://api.omise.co"
        self.auth = (settings.omise_secret_key, "")

    def create_charge(self, req: ChargeRequest) -> ChargeResult:
        _assert_omise_credentials_allowed()
        payload: dict = {
            "amount": req.amount_satang,
            "currency": req.currency.lower(),
            "metadata": {"order_id": req.order_id},
        }
        if req.source_type == "promptpay":
            payload["source"] = {"type": "promptpay"}
            if req.return_uri:
                payload["return_uri"] = req.return_uri
        elif req.token:
            payload["card"] = req.token
        else:
            raise ValueError("card token required for card payments")
        with httpx.Client(timeout=30.0) as client:
            r = client.post(
                f"{self.base}/charges",
                auth=self.auth,
                json=payload,
                headers={"Omise-Version": settings.omise_api_version},
            )
            r.raise_for_status()
            data = r.json()
        return self._map(data)

    def retrieve_charge(self, charge_id: str) -> ChargeResult:
        _assert_omise_credentials_allowed()
        with httpx.Client(timeout=30.0) as client:
            r = client.get(
                f"{self.base}/charges/{charge_id}",
                auth=self.auth,
                headers={"Omise-Version": settings.omise_api_version},
            )
            r.raise_for_status()
            data = r.json()
        return self._map(data)

    def _map(self, data: dict) -> ChargeResult:
        status = str(data.get("status") or "pending")
        paid = parse_paid_value(data.get("paid"), status)
        source = data.get("source") or {}
        qr = (source.get("scannable_code") or {}).get("image", {}).get("download_uri")
        md = data.get("metadata") or {}
        is_test = parse_livemode_value(data.get("livemode"))
        src_type = source.get("type") if source else None
        currency_raw = data.get("currency")
        currency = currency_raw.upper() if isinstance(currency_raw, str) and currency_raw else None
        return ChargeResult(
            charge_id=data["id"],
            status=status,
            authorize_uri=data.get("authorize_uri"),
            qr_image_uri=qr,
            paid=paid,
            failure_code=data.get("failure_code"),
            is_test=is_test,
            amount_satang=data.get("amount"),
            currency=currency,
            metadata_order_id=md.get("order_id"),
            source_type=src_type,
        )


def get_payment_provider() -> PaymentProvider:
    if settings.is_secure_env():
        if settings.payment_provider != "omise" or not settings.omise_secret_key:
            raise RuntimeError("production requires live Omise configuration")
        return OmiseLiveProvider()
    if settings.payment_provider == "omise" and settings.omise_secret_key:
        return OmiseLiveProvider()
    return OmiseMockProvider()