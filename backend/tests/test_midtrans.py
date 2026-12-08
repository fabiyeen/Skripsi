import hashlib

import pytest

from app.config import Settings
from app.models import PaymentStatus
from app.payments.base import InvalidNotification
from app.payments.midtrans import MidtransGateway

KEY = "SB-Mid-server-test"


def _payload(status="settlement", **kw):
    p = {"order_id": "TTABCDEF-1", "status_code": "200", "gross_amount": "100000.00",
         "transaction_status": status, "payment_type": "qris", **kw}
    p["signature_key"] = hashlib.sha512(
        f"{p['order_id']}{p['status_code']}{p['gross_amount']}{KEY}".encode()).hexdigest()
    return p


@pytest.fixture
def gw():
    return MidtransGateway(Settings(midtrans_server_key=KEY, payment_gateway="midtrans"))


@pytest.mark.parametrize("tx,expected", [
    ("settlement", PaymentStatus.SETTLED), ("pending", PaymentStatus.PENDING),
    ("deny", PaymentStatus.FAILED), ("expire", PaymentStatus.EXPIRED), ("cancel", PaymentStatus.FAILED),
])
def test_status_mapping(gw, tx, expected):
    n = gw.parse_notification(_payload(tx))
    assert n.status == expected and n.gateway_ref == "TTABCDEF-1" and n.method == "qris"


def test_bad_signature(gw):
    p = _payload()
    p["gross_amount"] = "1.00"
    with pytest.raises(InvalidNotification):
        gw.parse_notification(p)
