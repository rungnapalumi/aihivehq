from dataclasses import dataclass

import httpx

from app.config import settings
from app.services.payment_provider import ChargeRequest, ChargeResult, PaymentProvider


@dataclass
class MockChargeStore:
    charges: dict[str, ChargeResult]


_MOCK_STORE = MockChargeStore(charges={})


class OmiseMockProvider(PaymentProvider):
    def create_charge(self, req: ChargeRequest) -> ChargeResult:
        charge_id = f"chrg_test_{req.order_id[-12:]}"
        paid = req.source_type == "card" and req.token is not None
        result = ChargeResult(
            charge_id=charge_id,
            status="successful" if paid else "pending",
            authorize_uri=None if paid else f"https://pay.omise.co/promptpay/{charge_id}",
            paid=paid,
            is_test=True,
        )
        _MOCK_STORE.charges[charge_id] = result
        return result

    def retrieve_charge(self, charge_id: str) -> ChargeResult:
        if charge_id not in _MOCK_STORE.charges:
            return ChargeResult(charge_id=charge_id, status="failed", paid=False, is_test=True)
        return _MOCK_STORE.charges[charge_id]

    @staticmethod
    def mark_paid(charge_id: str) -> None:
        if charge_id in _MOCK_STORE.charges:
            _MOCK_STORE.charges[charge_id] = ChargeResult(
                charge_id=charge_id,
                status="successful",
                paid=True,
                is_test=True,
            )


class OmiseLiveProvider(PaymentProvider):
    def __init__(self):
        self.base = "https://api.omise.co"
        self.auth = (settings.omise_secret_key, "")

    def create_charge(self, req: ChargeRequest) -> ChargeResult:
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
        paid = data.get("paid") is True or data.get("status") == "successful"
        return ChargeResult(
            charge_id=data["id"],
            status=data.get("status", "pending"),
            authorize_uri=(data.get("authorize_uri") or (data.get("source") or {}).get("scannable_code", {}).get("image", {}).get("download_uri")),
            paid=paid,
            failure_code=data.get("failure_code"),
            is_test=not str(data.get("livemode", False)).lower() == "true" if "livemode" in data else True,
        )


def get_payment_provider() -> PaymentProvider:
    if settings.payment_provider == "omise" and settings.omise_secret_key:
        return OmiseLiveProvider()
    return OmiseMockProvider()