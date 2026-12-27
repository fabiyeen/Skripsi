"""Bugs found while rehearsing the stakeholder simulation (22 Dec 2026)."""

import csv
import io
from datetime import timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models import AuditLog, Order, Seat, Show, ShowSeat, Ticket
from app.services import tickets
from app.services.booking import now

from .conftest import order, pay


def _orders(client, show, headers):
    return client.get(f"/api/admin/shows/{show['id']}/orders", headers=headers).json()


def _order(client, code):
    return client.get(f"/api/orders/{code}").json()


def test_cancelled_order_is_not_revived_by_a_late_payment(client, show, admin_headers):
    seat = show["seats"][0]["id"]
    code = order(client, show, [seat]).json()["order_code"]
    ref = _order(client, code)["payment_url"].rsplit("/", 1)[1]
    oid = _orders(client, show, admin_headers)[0]["id"]
    client.post(f"/api/admin/orders/{oid}/cancel", json={"reason": "batal"}, headers=admin_headers)

    client.post(f"/api/payments/mock/{ref}/success")  # the payment page was still open
    assert _order(client, code)["status"] == "REFUND_REQUIRED"
    seats = client.get(f"/api/shows/{show['id']}").json()["seats"]
    assert next(s for s in seats if s["id"] == seat)["status"] == "AVAILABLE"
    with SessionLocal() as db:
        assert db.scalar(select(Ticket)) is None


def test_started_show_is_not_sold(client, show):
    with SessionLocal() as db:
        db.get(Show, show["id"]).starts_at = now() - timedelta(minutes=1)
        db.commit()
    assert show["id"] not in [s["id"] for s in client.get("/api/shows").json()]
    r = order(client, show, [show["seats"][0]["id"]])
    assert r.status_code == 409 and "sudah dimulai" in r.json()["detail"]


def test_unknown_show_address_is_404(client):
    assert client.get("/api/shows/bukan-id").status_code in (404, 422)


def test_failed_payment_offers_a_new_attempt_not_the_dead_link(client, show):
    code = order(client, show, [show["seats"][0]["id"]]).json()["order_code"]
    pay(client, code, "failure")
    assert _order(client, code)["payment_url"] is None
    url = client.post(f"/api/orders/{code}/pay").json()["payment_url"]
    assert url.endswith("-2") and _order(client, code)["payment_url"] == url


def test_failed_email_is_visible_and_resend_fixes_it(client, show, admin_headers, monkeypatch):
    real = tickets.send_email

    def broken(*_):
        raise OSError("smtp down")

    monkeypatch.setattr(tickets, "send_email", broken)
    code = order(client, show, [show["seats"][0]["id"]]).json()["order_code"]
    assert _order(client, code)["ticket_status"] is None
    pay(client, code)
    o = _order(client, code)
    assert o["status"] == "PAID" and o["ticket_status"] == "FAILED"
    row = _orders(client, show, admin_headers)[0]
    assert row["ticket_status"] == "FAILED" and row["ticket_sent_at"] is None

    monkeypatch.setattr(tickets, "send_email", real)
    client.post(f"/api/admin/orders/{row['id']}/resend-ticket", headers=admin_headers)
    assert _order(client, code)["ticket_status"] == "SENT"


def test_seat_label_names_the_section(client, show, admin_headers):
    """A hall with wings has an A1 in every section; the ticket must say which one."""
    with SessionLocal() as db:
        ss = db.get(ShowSeat, show["seats"][0]["id"])
        seat = db.get(Seat, ss.seat_id)
        seat.section, short = "Kiri", seat.short_label
        db.commit()
    code = order(client, show, [show["seats"][0]["id"], show["seats"][1]["id"]]).json()["order_code"]
    pay(client, code)
    assert f"Kiri {short}" in _order(client, code)["seats"]
    assert not any("Main" in s for s in _order(client, code)["seats"])
    with SessionLocal() as db:
        o = db.scalars(select(Order)).one()
        msg = tickets.build_email(o, [i.ticket for i in o.items], tickets_settings())
        assert f"Kursi Kiri {short}" in msg.get_body(("plain",)).get_content()
        assert ">Kiri</div>" in msg.get_body(("html",)).get_content()


def tickets_settings():
    from app.config import get_settings

    return get_settings()


def test_order_seats_are_in_reading_order(client, show):
    by = {s["label"]: s["id"] for s in show["seats"]}
    code = order(client, show, [by["B1"], by["A10"], by["A2"]]).json()["order_code"]
    assert _order(client, code)["seats"] == ["A2", "A10", "B1"]


def test_admin_action_count_is_per_order_and_ignores_check_in(client, show, admin_headers):
    codes = []
    for i in range(2):
        code = order(client, show, [show["seats"][i]["id"]]).json()["order_code"]
        pay(client, code)
        codes.append(code)
    with SessionLocal() as db:
        payloads = [t.qr_payload for t in db.scalars(select(Ticket))]
        db.get(Show, show["id"]).starts_at = now() + timedelta(minutes=30)
        db.commit()
    for p in payloads:
        assert client.post("/api/admin/tickets/check-in", json={"payload": p}, headers=admin_headers).status_code == 200
    oid = next(o["id"] for o in _orders(client, show, admin_headers) if o["order_code"] == codes[0])
    client.post(f"/api/admin/orders/{oid}/resend-ticket", headers=admin_headers)
    client.post(f"/api/admin/orders/{oid}/cancel", json={"reason": "x"}, headers=admin_headers)
    m = client.get(f"/api/admin/metrics?event_id={show['event_id']}", headers=admin_headers).json()
    assert m["admin_hours"]["orders_with_admin_action"] == 1


def test_time_entry_can_be_deleted(client, show, admin_headers):
    ev = show["event_id"]
    eid = client.post("/api/admin/time-entries", headers=admin_headers,
                      json={"event_id": ev, "category": "RECAP", "minutes": 90}).json()["id"]
    assert client.delete(f"/api/admin/time-entries/{eid}").status_code == 401
    assert client.delete(f"/api/admin/time-entries/{eid}", headers=admin_headers).status_code == 200
    assert client.delete(f"/api/admin/time-entries/{eid}", headers=admin_headers).status_code == 404
    m = client.get(f"/api/admin/metrics?event_id={ev}", headers=admin_headers).json()
    assert m["admin_hours"]["total_minutes"] == 0
    with SessionLocal() as db:
        assert db.scalars(select(AuditLog).where(AuditLog.action == "TIME_ENTRY_DELETED")).one().detail["minutes"] == "90"


def test_csv_opens_cleanly_in_excel(client, show, admin_headers):
    code = order(client, show, [show["seats"][0]["id"]]).json()["order_code"]
    pay(client, code)
    raw = client.get(f"/api/admin/shows/{show['id']}/orders.csv", headers=admin_headers).content
    assert raw.startswith(b"\xef\xbb\xbf")
    row = next(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert row["order_code"] == code and "." not in row["total"]
    assert len(row["paid_at"]) == 19 and "T" not in row["paid_at"]  # 2026-12-24 19:05:00, WIB
