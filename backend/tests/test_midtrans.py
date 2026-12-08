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


# ---------------------------------------------------------------------------
# Full QRIS flow against a fake Midtrans (no network, no real keys)
# ---------------------------------------------------------------------------

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.payments import get_gateway  # noqa: E402
from tests.conftest import order  # noqa: E402


class FakeMidtrans:
    """Answers /v2/charge and /v2/{id}/status like the Midtrans sandbox."""

    def __init__(self):
        self.tx: dict[str, dict] = {}
        self.charges: list[dict] = []
        self.status_calls = 0

    def _signed(self, d: dict, status_code: str) -> dict:
        d = d | {"status_code": status_code}
        d["signature_key"] = hashlib.sha512(
            f"{d['order_id']}{status_code}{d['gross_amount']}{KEY}".encode()).hexdigest()
        return d

    def post(self, url, json=None, auth=None, timeout=None):
        assert url == "https://api.sandbox.midtrans.com/v2/charge" and auth == (KEY, "")
        self.charges.append(json)
        oid, amount = json["transaction_details"]["order_id"], json["transaction_details"]["gross_amount"]
        self.tx[oid] = {"order_id": oid, "gross_amount": f"{amount}.00", "payment_type": "qris",
                        "transaction_status": "pending"}
        body = {"status_code": "201", "transaction_status": "pending", "order_id": oid,
                "qr_string": f"00020101021226-fake-{oid}",
                "actions": [{"name": "generate-qr-code", "method": "GET",
                             "url": f"https://api.sandbox.midtrans.com/v2/qris/{oid}/qr-code"}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    def get(self, url, auth=None, timeout=None):
        self.status_calls += 1
        oid = url.split("/v2/")[1].removesuffix("/status")
        req = httpx.Request("GET", url)
        if oid not in self.tx:
            return httpx.Response(200, json={"status_code": "404", "status_message": "Transaction doesn't exist."},
                                  request=req)
        t = self.tx[oid]
        return httpx.Response(200, json=self._signed(t, "200" if t["transaction_status"] == "settlement" else "201"),
                              request=req)

    def simulate_pay(self, oid):
        self.tx[oid]["transaction_status"] = "settlement"


@pytest.fixture
def midtrans(monkeypatch):
    fake = FakeMidtrans()
    monkeypatch.setenv("PAYMENT_GATEWAY", "midtrans")
    monkeypatch.setenv("MIDTRANS_SERVER_KEY", KEY)
    monkeypatch.setattr("app.payments.midtrans.httpx.post", fake.post)
    monkeypatch.setattr("app.payments.midtrans.httpx.get", fake.get)
    get_settings.cache_clear()
    get_gateway.cache_clear()
    yield fake
    get_settings.cache_clear()
    get_gateway.cache_clear()


def test_qris_charge_poll_paid_ticket(midtrans, client, show):
    seat = next(s for s in show["seats"] if s["status"] == "AVAILABLE")
    r = order(client, show, [seat["id"]])
    assert r.status_code == 201, r.text
    code = r.json()["order_code"]
    assert r.json()["payment_url"].endswith(f"/orders/{code}")  # our own page shows the QR

    charge = midtrans.charges[0]
    assert charge["payment_type"] == "qris" and charge["custom_expiry"]["unit"] == "minute"
    oid = charge["transaction_details"]["order_id"]

    o = client.get(f"/api/orders/{code}").json()
    assert o["qris"]["gateway_image_url"].endswith(f"/v2/qris/{oid}/qr-code")
    img = client.get(o["qris"]["image_path"])
    assert img.status_code == 200 and img.content[:4] == b"\x89PNG"

    # Not paid yet: polling changes nothing.
    o = client.post(f"/api/orders/{code}/check-payment").json()
    assert o["status"] == "PENDING_PAYMENT" and o["qris"]

    # Buyer pays in the simulator; the next poll detects it.
    midtrans.simulate_pay(oid)
    o = client.post(f"/api/orders/{code}/check-payment").json()
    assert o["status"] == "PAID" and o["qris"] is None

    # Webhook arriving afterwards is a harmless duplicate.
    payload = midtrans._signed(midtrans.tx[oid], "200")
    assert client.post("/api/payments/notification", json=payload).status_code == 200
    seats = {s["id"]: s for s in client.get(f"/api/shows/{show['id']}").json()["seats"]}
    assert seats[seat["id"]]["status"] == "BOOKED"


def test_background_poll_marks_paid(midtrans, client, show):
    from app.main import poll_payments_once

    seat = next(s for s in show["seats"] if s["status"] == "AVAILABLE")
    code = order(client, show, [seat["id"]]).json()["order_code"]
    assert poll_payments_once() == 0
    midtrans.simulate_pay(midtrans.charges[0]["transaction_details"]["order_id"])
    assert poll_payments_once() == 1
    assert client.get(f"/api/orders/{code}").json()["status"] == "PAID"
    assert poll_payments_once() == 0  # nothing left to ask about


def test_status_poll_rejects_forged_answer(midtrans, gw, monkeypatch):
    midtrans.tx["X-1"] = {"order_id": "X-1", "gross_amount": "1.00", "transaction_status": "settlement"}
    real_get = midtrans.get

    def forged(url, auth=None, timeout=None):
        r = real_get(url, auth, timeout).json()
        r["signature_key"] = "0" * 128
        return httpx.Response(200, json=r, request=httpx.Request("GET", url))

    monkeypatch.setattr("app.payments.midtrans.httpx.get", forged)
    with pytest.raises(InvalidNotification):
        gw.get_status("X-1")


def test_separate_signature_secret_key():
    """Accounts since Oct 2026 sign with a Signature Secret Key, not the server key."""
    g = MidtransGateway(Settings(midtrans_server_key=KEY, midtrans_signature_key="SIG", payment_gateway="midtrans"))
    p = {"order_id": "A-1", "status_code": "200", "gross_amount": "5.00", "transaction_status": "settlement"}
    p["signature_key"] = hashlib.sha512(b"A-12005.00SIG").hexdigest()
    assert g.parse_notification(p).status == PaymentStatus.SETTLED
    with pytest.raises(InvalidNotification):
        g.parse_notification(_payload())  # signed with the server key -> rejected
