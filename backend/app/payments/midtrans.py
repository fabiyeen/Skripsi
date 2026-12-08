"""Midtrans (sandbox by default). Two ways to pay, chosen with MIDTRANS_PAYMENT in .env:

- "qris" (default): Core API charge with payment_type=qris. Our own order page shows
  the QR code and the hold countdown. In the sandbox you pay with the QRIS simulator.
- "snap": Midtrans' hosted Snap page, where the buyer picks any method.

How we learn that a payment is done (both run the same idempotent logic,
booking.apply_notification):
1. Webhook: Midtrans POSTs to /api/payments/notification. Checked with signature_key.
2. Polling: we GET /v2/{order_id}/status. Needed on localhost, where Midtrans
   cannot reach our webhook.

Docs: https://docs.midtrans.com/reference/qris
      https://docs.midtrans.com/reference/get-transaction-status
      https://docs.midtrans.com/docs/https-notification-webhooks
      https://docs.midtrans.com/docs/testing-payment-on-sandbox
      https://docs.midtrans.com/docs/access-keys  (server key permissions, signature key)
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
            raise RuntimeError("MIDTRANS_SERVER_KEY is not set (see docs/run-it-yourself.md)")
        if settings.midtrans_payment not in ("qris", "snap"):
            raise RuntimeError("MIDTRANS_PAYMENT must be qris or snap")
        self.settings = settings
        prod = settings.midtrans_is_production
        self.snap_url = ("https://app.midtrans.com" if prod else "https://app.sandbox.midtrans.com") \
            + "/snap/v1/transactions"
        self.api_base = "https://api.midtrans.com" if prod else "https://api.sandbox.midtrans.com"

    @property
    def _auth(self) -> tuple[str, str]:
        return (self.settings.midtrans_server_key, "")

    def _common_body(self, req: PaymentRequest) -> dict:
        return {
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
        }

    def create_payment(self, req: PaymentRequest) -> CreatedPayment:
        if self.settings.midtrans_payment == "qris":
            return self._create_qris(req)
        body = self._common_body(req) | {
            "expiry": {"unit": "minute", "duration": req.expiry_minutes},
            "callbacks": {"finish": f"{self.settings.frontend_url}/orders/{req.order_code}"},
        }
        resp = httpx.post(self.snap_url, json=body, auth=self._auth, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        return CreatedPayment(gateway_ref=req.gateway_ref, payment_url=data["redirect_url"], raw=data)

    def _create_qris(self, req: PaymentRequest) -> CreatedPayment:
        body = self._common_body(req) | {
            "payment_type": "qris",
            "qris": {"acquirer": "gopay"},
            # The QR stops working when our seat hold ends.
            "custom_expiry": {"expiry_duration": req.expiry_minutes, "unit": "minute"},
        }
        resp = httpx.post(f"{self.api_base}/v2/charge", json=body, auth=self._auth, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        # Midtrans answers HTTP 200 even for some errors; the real code is in the body.
        if str(data.get("status_code")) not in ("200", "201"):
            raise RuntimeError(f"Midtrans {data.get('status_code')}: {data.get('status_message')}")
        actions = {a.get("name"): a.get("url") for a in data.get("actions", [])}
        image = actions.get("generate-qr-code") or actions.get("generate-qr-code-v2")
        if not image and not data.get("qr_string"):
            raise RuntimeError("Midtrans did not return a QR code")
        return CreatedPayment(
            gateway_ref=req.gateway_ref,
            payment_url=f"{self.settings.frontend_url}/orders/{req.order_code}",  # our page shows the QR
            raw=data, qr_image_url=image, qr_string=data.get("qr_string"),
        )

    def _check_signature(self, payload: dict) -> None:
        try:
            order_id = payload["order_id"]
            status_code = payload["status_code"]
            gross = payload["gross_amount"]
            signature = payload["signature_key"]
        except KeyError as e:
            raise InvalidNotification(f"missing {e}") from e
        secret = self.settings.midtrans_signature_key or self.settings.midtrans_server_key
        expected = hashlib.sha512(f"{order_id}{status_code}{gross}{secret}".encode()).hexdigest()
        if not hmac.compare_digest(expected, str(signature)):
            raise InvalidNotification("bad signature")

    def parse_notification(self, payload: dict) -> GatewayNotification:
        self._check_signature(payload)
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
        return GatewayNotification(payload["order_id"], status, Decimal(payload["gross_amount"]),
                                   payload.get("payment_type"), payload)

    def get_status(self, gateway_ref: str) -> GatewayNotification | None:
        resp = httpx.get(f"{self.api_base}/v2/{gateway_ref}/status", auth=self._auth, timeout=10)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        data = resp.json()
        if "transaction_status" not in data:
            return None  # e.g. {"status_code": "404", "status_message": "Transaction doesn't exist."}
        # Same check as the webhook, so polling can never be fooled more easily than it.
        return self.parse_notification(data)
