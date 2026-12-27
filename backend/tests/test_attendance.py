"""Changes asked for after the stakeholder demo (26 Dec 2026): 10 seats per order, the
check-in window, attendance per order, and the seat count stored on each order."""

import csv
import io
from datetime import datetime, timedelta, timezone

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


# ---- start and end time for scanning, per show (Admin > Konten)

def _detail(client, show, headers):
    return client.get(f"/api/admin/shows/{show['id']}/detail", headers=headers).json()


def _patch(client, show, headers, **times):
    body = {k: v.isoformat() if v else None for k, v in times.items()}
    return client.patch(f"/api/admin/shows/{show['id']}", json=body, headers=headers)


def _window(detail):
    return tuple(datetime.fromisoformat(detail[k]) for k in ("starts_at", "check_in_opens_at", "check_in_closes_at"))


def test_window_defaults_to_one_hour_before_and_three_hours_long(client, show, admin_headers):
    d = _detail(client, show, admin_headers)
    start, opens, closes = _window(d)
    assert (start - opens, closes - opens) == (timedelta(hours=1), timedelta(hours=3))
    assert d["check_in_custom"] is False


def test_admin_times_decide_when_a_ticket_can_be_scanned(client, show, admin_headers):
    _, (payload,) = _paid(client, show)
    start = _window(_detail(client, show, admin_headers))[0]  # two weeks away
    r = _patch(client, show, admin_headers, check_in_opens_at=now() + timedelta(minutes=5), check_in_closes_at=start)
    assert r.status_code == 200 and r.json()["check_in_custom"] is True
    assert _scan(client, admin_headers, payload).json()["reason"] == "TOO_EARLY"
    _patch(client, show, admin_headers, check_in_opens_at=now() - timedelta(minutes=5))
    assert _scan(client, admin_headers, payload).status_code == 200


def test_end_time_closes_the_scan(client, show, admin_headers):
    _, (payload,) = _paid(client, show)
    _start_in(show, -20)
    _patch(client, show, admin_headers, check_in_closes_at=now() - timedelta(minutes=10))
    assert _scan(client, admin_headers, payload).json()["reason"] == "TOO_LATE"
    assert _row(client, show, admin_headers)["check_in_closed"] is True


def test_empty_times_go_back_to_the_default(client, show, admin_headers):
    before = _detail(client, show, admin_headers)
    start = _window(before)[0]
    _patch(client, show, admin_headers, check_in_opens_at=start - timedelta(hours=2), check_in_closes_at=start)
    assert _patch(client, show, admin_headers, check_in_opens_at=None, check_in_closes_at=None).json() == before


@pytest.mark.parametrize("opens, closes", [(1, 2), (-3, -2), (-1, -1)])  # hours from the start
def test_window_must_include_the_start_of_the_show(client, show, admin_headers, opens, closes):
    before = _detail(client, show, admin_headers)
    start = _window(before)[0]
    r = _patch(client, show, admin_headers, check_in_opens_at=start + timedelta(hours=opens),
               check_in_closes_at=start + timedelta(hours=closes))
    assert r.status_code == 422 and "scan" in r.json()["detail"].lower()
    assert _detail(client, show, admin_headers) == before


def test_moving_the_show_moves_its_own_scan_times_along(client, show, admin_headers):
    start = _window(_detail(client, show, admin_headers))[0]
    _patch(client, show, admin_headers, check_in_opens_at=start - timedelta(minutes=90),
           check_in_closes_at=start + timedelta(minutes=30))
    s, o, c = _window(_patch(client, show, admin_headers, starts_at=start + timedelta(days=3)).json())
    assert (s - start, s - o, c - s) == (timedelta(days=3), timedelta(minutes=90), timedelta(minutes=30))


def test_email_names_the_dates_when_scanning_opens_on_another_day(client, show):
    _paid(client, show)
    with SessionLocal() as db:
        o = db.scalars(select(Order)).one()
        o.show.starts_at = datetime(2027, 1, 5, 12, tzinfo=timezone.utc)
        o.show.check_in_opens_at = datetime(2027, 1, 4, 3, tzinfo=timezone.utc)
        msg = tickets.build_email(o, [i.ticket for i in o.items], Settings(_env_file=None))
        for kind in ("plain", "html"):
            assert ("Senin, 4 Januari 2027 pukul 10.00 WIB sampai Selasa, 5 Januari 2027 pukul 21.00 WIB"
                    in msg.get_body((kind,)).get_content())


def test_database_of_the_previous_version_gets_the_new_columns(client, show):
    with engine.begin() as c:
        c.execute(text("ALTER TABLE shows DROP COLUMN IF EXISTS check_in_opens_at, DROP COLUMN IF EXISTS check_in_closes_at"))
    init_db()
    with SessionLocal() as db:
        assert db.scalar(text("SELECT count(*) FROM shows WHERE check_in_opens_at IS NULL AND check_in_closes_at IS NULL")) == 2


def test_shows_at_the_same_time_keep_their_order_after_an_edit(client, show, admin_headers):
    """Otherwise two schedule cards swap places in Konten and the admin edits the wrong one."""
    start = _window(_detail(client, show, admin_headers))[0]
    ids = [s["id"] for s in client.get("/api/shows").json()]
    with SessionLocal() as db:
        for sh in db.scalars(select(Show)):
            sh.starts_at = start
        db.commit()

    def listed():
        return [s["id"] for s in client.get(f"/api/admin/events/{show['event_id']}", headers=admin_headers).json()["shows"]]

    before = listed()
    for sid in ids:
        _patch(client, {"id": sid}, admin_headers, check_in_closes_at=start + timedelta(hours=1))
        assert listed() == before
