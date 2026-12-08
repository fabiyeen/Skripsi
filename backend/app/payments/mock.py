"""Fake gateway so the full flow works without any payment account.
The frontend page /pay/mock/<ref> lets you press "pay" or "fail"; that sends a
signed notification to the same webhook endpoint a real gateway would use."""

import hashlib
import hmac
from decimal import Decimal

from ..config import Settings
from ..models import PaymentStatus
from .base import CreatedPayment, GatewayNotification, InvalidNotification, PaymentRequest


class MockGateway:
    name = "mock"

    def __init__(self, settings: Settings):
        self.settings = settings

    def sign(self, gateway_ref: str, result: str, amount: str) -> str:
        msg = f"{gateway_ref}|{result}|{amount}".encode()
        return hmac.new(self.settings.jwt_secret.encode(), msg, hashlib.sha256).hexdigest()

    def create_payment(self, req: PaymentRequest) -> CreatedPayment:
        url = f"{self.settings.frontend_url}/pay/mock/{req.gateway_ref}"
        return CreatedPayment(gateway_ref=req.gateway_ref, payment_url=url, raw={"mock": True})

    def build_notification(self, gateway_ref: str, result: str, amount: Decimal) -> dict:
        amt = f"{amount:.2f}"
        return {"gateway_ref": gateway_ref, "result": result, "amount": amt, "method": "MOCK",
                "signature": self.sign(gateway_ref, result, amt)}

    def parse_notification(self, payload: dict) -> GatewayNotification:
        try:
            ref, result, amount = payload["gateway_ref"], payload["result"], payload["amount"]
        except KeyError as e:
            raise InvalidNotification(f"missing {e}") from e
        if not hmac.compare_digest(self.sign(ref, result, amount), str(payload.get("signature", ""))):
            raise InvalidNotification("bad signature")
        status = {"success": PaymentStatus.SETTLED, "failure": PaymentStatus.FAILED,
                  "expire": PaymentStatus.EXPIRED}.get(result, PaymentStatus.PENDING)
        return GatewayNotification(ref, status, Decimal(amount), payload.get("method"), payload)

    def get_status(self, gateway_ref: str) -> GatewayNotification | None:
        return None  # the mock page calls the webhook directly; nothing to poll
