from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ChargeRequest:
    amount_satang: int
    currency: str
    order_id: str
    source_type: str
    token: str | None = None
    return_uri: str | None = None


@dataclass
class ChargeResult:
    charge_id: str
    status: str
    authorize_uri: str | None = None
    qr_image_uri: str | None = None
    paid: bool = False
    failure_code: str | None = None
    is_test: bool | None = True
    amount_satang: int | None = None
    currency: str | None = None
    metadata_order_id: str | None = None
    source_type: str | None = "promptpay"


class PaymentProvider(ABC):
    @abstractmethod
    def create_charge(self, req: ChargeRequest) -> ChargeResult:
        pass

    @abstractmethod
    def retrieve_charge(self, charge_id: str) -> ChargeResult:
        pass


class StripePromptPayStub(PaymentProvider):
    """Stub for future Stripe PromptPay fallback."""

    def create_charge(self, req: ChargeRequest) -> ChargeResult:
        raise NotImplementedError("Stripe PromptPay not wired in Stage 2")

    def retrieve_charge(self, charge_id: str) -> ChargeResult:
        raise NotImplementedError("Stripe PromptPay not wired in Stage 2")