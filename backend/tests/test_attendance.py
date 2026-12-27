"""Changes asked for after the stakeholder demo (26 Dec 2026): 10 seats per order, the
check-in window, attendance per order, and the seat count stored on each order."""

import csv
import io
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.config import Settings
from app.db import SessionLocal, engine
from app.main import init_db
from app.models import Order, Show, Ticket
from app.services import tickets
from app.services.booking import now

from .conftest import order, pay


def _paid(client, show, n=1, first=0):
    code = order(client, show, [s["id"] for s in show["seats"][first:first + n]]).json()["order_code"]
    pay(client, code)
    with SessionLocal() as db:
        return code, [t.qr_payload for t in db.scalars(select(Ticket)) if t.ticket_code.startswith(code)]


def _start_in(show, minutes):
    with SessionLocal() as db:
        db.get(Show, show["id"]).starts_at = now() + timedelta(minutes=minutes)
        db.commit()


def _scan(client, headers, payload):
    return client.post("/api/admin/tickets/check-in", json={"payload": payload}, headers=headers)


def _row(client, show, headers):
    return client.get(f"/api/admin/shows/{show['id']}/orders", headers=headers).json()[0]


# ---- seats per order

def test_default_limit_is_ten_seats():
    assert Settings(_env_file=None).max_seats_per_order == 10


def test_ten_seats_can_be_bought_but_not_eleven(client, show):
    ids = [s["id"] for s in show["seats"]]
    r = order(client, show, ids[:11])
    assert r.status_code == 422 and "Maksimal 10" in r.json()["detail"]
    code, payloads = _paid(client, show, 10)
    assert len(payloads) == 10
    assert client.get(f"/api/orders/{code}").json()["ticket_status"] == "SENT"


def test_seat_count_is_stored_with_the_order(client, show, admin_headers):
    order(client, show, [s["id"] for s in show["seats"][:3]])
    with SessionLocal() as db:
        assert db.scalar(text("SELECT seat_count FROM orders")) == 3
    assert _row(client, show, admin_headers)["seat_count"] == 3


def test_older_database_gets_seat_counts_and_keeps_its_orders(client, show):
    _paid(client, show, 2)
    with engine.begin() as c:
        c.execute(text("ALTER TABLE orders DROP COLUMN seat_count"))
    init_db()
    init_db()  # runs on every start
    with SessionLocal() as db:
        o = db.scalars(select(Order)).one()
        assert (o.status, o.seat_count, len(o.items)) == ("PAID", 2, 2)


def test_order_made_by_the_old_version_during_a_deploy_gets_its_count(client, show):
    """The old server copy keeps selling for a moment after the column was added."""
    order(client, show, [s["id"] for s in show["seats"][:4]])
    with engine.begin() as c:
        c.execute(text("UPDATE orders SET seat_count = NULL"))
    init_db()
    with SessionLocal() as db:
        assert db.scalars(select(Order)).one().seat_count == 4


# ---- check-in window: opens 1 hour before the start, closes 3 hours after opening

@pytest.mark.parametrize("starts_in, allowed", [(61, False), (59, True), (0, True), (-119, True), (-121, False)])
def test_scan_only_works_inside_the_window(client, show, admin_headers, starts_in, allowed):
    _, (payload,) = _paid(client, show)
    _start_in(show, starts_in)
    r = _scan(client, admin_headers, payload)
    assert r.status_code == (200 if allowed else 409)
    with SessionLocal() as db:
        assert (db.scalars(select(Ticket)).one().checked_in_at is not None) is allowed


def test_too_early_scan_says_which_show_the_ticket_is_for(client, show, admin_headers):
    _, (payload,) = _paid(client, show)
    with SessionLocal() as db:
        start = (now() + timedelta(days=2)).replace(hour=12, minute=0, second=0, microsecond=0)  # 19.00 WIB
        db.get(Show, show["id"]).starts_at = start
        db.commit()
    body = _scan(client, admin_headers, payload).json()
    assert body["reason"] == "TOO_EARLY"
    date, _ = tickets._when(start)
    assert date in body["detail"] and "19.00 WIB" in body["detail"] and "18.00 WIB" in body["detail"]
    assert body["show_title"] == show["event_title"] and body["seat"] == show["seats"][0]["label"]


def test_too_late_scan_is_marked_expired(client, show, admin_headers):
    _, (payload,) = _paid(client, show)
    _start_in(show, -180)
    assert _scan(client, admin_headers, payload).json()["reason"] == "TOO_LATE"


def test_used_ticket_is_still_reported_as_used_after_the_window(client, show, admin_headers):
    _, (payload,) = _paid(client, show)
    _start_in(show, 30)
    _scan(client, admin_headers, payload)
    _start_in(show, -300)
    assert _scan(client, admin_headers, payload).json()["already_checked_in"] is True


def test_email_says_when_the_qr_can_be_scanned(client, show):
    _paid(client, show)
    with SessionLocal() as db:
        o = db.scalars(select(Order)).one()
        o.show.starts_at = o.show.starts_at.replace(hour=12, minute=0)
        msg = tickets.build_email(o, [i.ticket for i in o.items], Settings(_env_file=None))
        for kind in ("plain", "html"):
            assert "18.00 WIB sampai 21.00 WIB" in msg.get_body((kind,)).get_content()


# ---- attendance

def test_dashboard_and_csv_show_who_came(client, show, admin_headers):
    code, payloads = _paid(client, show, 3)
    _start_in(show, 30)
    for p in payloads[:2]:
        assert _scan(client, admin_headers, p).status_code == 200
    row = _row(client, show, admin_headers)
    assert (row["seat_count"], row["checked_in_count"], row["check_in_closed"]) == (3, 2, False)
    _start_in(show, -121)
    assert _row(client, show, admin_headers)["check_in_closed"] is True
    raw = client.get(f"/api/admin/shows/{show['id']}/orders.csv", headers=admin_headers).content
    line = next(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert (line["order_code"], line["seat_count"], line["checked_in"]) == (code, "3", "2")
