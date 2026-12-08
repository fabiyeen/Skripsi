from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from ..models import PaymentStatus


class InvalidNotification(Exception):
    """Webhook signature or content is not valid."""


@dataclass
class CreatedPayment:
    gateway_ref: str
    payment_url: str
    raw: dict = field(default_factory=dict)


@dataclass
class GatewayNotification:
    gateway_ref: str
    status: PaymentStatus
    amount: Decimal
    method: str | None
    raw: dict


@dataclass
class PaymentRequest:
    gateway_ref: str  # unique per attempt, e.g. "TTAB12CD-1"
    order_code: str
    amount: Decimal
    buyer_name: str
    buyer_email: str
    buyer_phone: str | None
    items: list[tuple[str, Decimal]]  # (label, price)
    expiry_minutes: int


class PaymentGateway(Protocol):
    name: str

    def create_payment(self, req: PaymentRequest) -> CreatedPayment: ...

    def parse_notification(self, payload: dict) -> GatewayNotification: ...
