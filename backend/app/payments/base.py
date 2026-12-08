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
    # QRIS only: the QR image URL from the gateway and/or the raw QR text.
    qr_image_url: str | None = None
    qr_string: str | None = None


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

    def get_status(self, gateway_ref: str) -> GatewayNotification | None:
        """Ask the gateway for the current status (fallback when the webhook cannot
        reach us, e.g. on localhost). None = gateway has nothing to report."""
        ...
