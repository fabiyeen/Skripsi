"""Midtrans Snap (sandbox by default). Midtrans is still an assumption; swap this
file for another gateway by implementing the same two methods.

Docs: https://docs.midtrans.com/reference/backend-integration
      https://docs.midtrans.com/docs/https-notification-webhooks
"""

import hashlib
import hmac
from decimal import Decimal

import httpx

from ..config import Settings
from ..models import PaymentStatus
from .base import CreatedPayment, GatewayNotification, InvalidNotification, PaymentRequest


class MidtransGateway:
    name = "midtrans"

    def __init__(self, settings: Settings):
        if not settings.midtrans_server_key:
            raise RuntimeError("MIDTRANS_SERVER_KEY is not set")
        self.settings = settings
        self.snap_url = (
            "https://app.midtrans.com/snap/v1/transactions"
            if settings.midtrans_is_production
            else "https://app.sandbox.midtrans.com/snap/v1/transactions"
        )

    def create_payment(self, req: PaymentRequest) -> CreatedPayment:
        body = {
            "transaction_details": {"order_id": req.gateway_ref, "gross_amount": int(req.amount)},
            "item_details": [
                {"id": label, "name": f"Kursi {label}", "price": int(price), "quantity": 1}
                for label, price in req.items
            ],
            "customer_details": {
                "first_name": req.buyer_name,
                "email": req.buyer_email,
                "phone": req.buyer_phone or "",
            },
            "expiry": {"unit": "minute", "duration": req.expiry_minutes},
            "callbacks": {"finish": f"{self.settings.frontend_url}/orders/{req.order_code}"},
        }
        resp = httpx.post(self.snap_url, json=body, auth=(self.settings.midtrans_server_key, ""), timeout=15)
        resp.raise_for_status()
        data = resp.json()
        return CreatedPayment(gateway_ref=req.gateway_ref, payment_url=data["redirect_url"], raw=data)

    def parse_notification(self, payload: dict) -> GatewayNotification:
        try:
            order_id = payload["order_id"]
            status_code = payload["status_code"]
            gross = payload["gross_amount"]
            signature = payload["signature_key"]
        except KeyError as e:
            raise InvalidNotification(f"missing {e}") from e
        expected = hashlib.sha512(
            f"{order_id}{status_code}{gross}{self.settings.midtrans_server_key}".encode()
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise InvalidNotification("bad signature")

        tx = payload.get("transaction_status")
        fraud = payload.get("fraud_status", "accept")
        if tx == "settlement" or (tx == "capture" and fraud == "accept"):
            status = PaymentStatus.SETTLED
        elif tx in ("deny", "cancel", "failure") or (tx == "capture" and fraud != "accept"):
            status = PaymentStatus.FAILED
        elif tx == "expire":
            status = PaymentStatus.EXPIRED
        else:
            status = PaymentStatus.PENDING
        return GatewayNotification(order_id, status, Decimal(gross), payload.get("payment_type"), payload)
