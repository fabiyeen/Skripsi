from datetime import timedelta

from app.config import get_settings

from .conftest import order, pay


def test_requires_login(client, show):
    assert client.get("/api/admin/shows").status_code == 401


def test_dashboard_seat_map_orders_csv(client, show, admin_headers):
    seat = show["seats"][0]
    code = order(client, show, [seat["id"]]).json()["order_code"]
    pay(client, code)

    seats = client.get(f"/api/admin/shows/{show['id']}/seats", headers=admin_headers).json()
    s = next(x for x in seats if x["id"] == seat["id"])
    assert s["status"] == "BOOKED" and s["buyer_name"] == "Budi Santoso" and s["order_code"] == code

    orders = client.get(f"/api/admin/shows/{show['id']}/orders", headers=admin_headers).json()
    assert orders[0]["ticket_sent_at"] is not None
    csv = client.get(f"/api/admin/shows/{show['id']}/orders.csv", headers=admin_headers).text
    assert code in csv and "budi@example.com" in csv


def test_cancel_frees_seat(client, show, admin_headers):
    seat = show["seats"][1]["id"]
    code = order(client, show, [seat]).json()["order_code"]
    pay(client, code)
    oid = client.get(f"/api/admin/shows/{show['id']}/orders", headers=admin_headers).json()[0]["id"]
    r = client.post(f"/api/admin/orders/{oid}/cancel", json={"reason": "refund"}, headers=admin_headers)
    assert r.json()["status"] == "CANCELLED"
    assert order(client, show, [seat]).status_code == 201


def test_check_in(client, show, admin_headers):
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Show, Ticket
    from app.services.booking import now

    code = order(client, show, [show["seats"][2]["id"]]).json()["order_code"]
    pay(client, code)
    with SessionLocal() as db:
        payload = db.scalars(select(Ticket)).one().qr_payload
        db.get(Show, show["id"]).starts_at = now() + timedelta(minutes=30)
        db.commit()
    r = client.post("/api/admin/tickets/check-in", json={"payload": payload}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["already_checked_in"] is False
    r = client.post("/api/admin/tickets/check-in", json={"payload": payload}, headers=admin_headers)
    assert r.json()["already_checked_in"] is True
    bad = client.post("/api/admin/tickets/check-in", json={"payload": payload[:-1] + "x"}, headers=admin_headers)
    assert bad.status_code == 400


def test_metrics(client, show, admin_headers):
    code = order(client, show, [show["seats"][3]["id"]]).json()["order_code"]
    pay(client, code)
    ev = show["event_id"]
    for cat, m in [("PREPARATION", 30), ("RECAP", 15)]:
        r = client.post("/api/admin/time-entries", json={"event_id": ev, "category": cat, "minutes": m},
                        headers=admin_headers)
        assert r.status_code == 201
    m = client.get(f"/api/admin/metrics?event_id={ev}", headers=admin_headers).json()
    assert m["processing_time"]["count"] == 1
    assert m["processing_time"]["p95"] < 5
    assert m["admin_hours"]["total_minutes"] == 45
    assert m["admin_hours"]["paid_orders"] == 1


def test_create_venue_event_show(client, admin_headers):
    v = client.post("/api/admin/venues", json={"name": "Aula", "rows": ["A", "B"], "seats_per_row": 5,
                                               "vip_rows": ["A"]}, headers=admin_headers).json()["id"]
    e = client.post("/api/admin/events", json={"title": "Lakon Baru"}, headers=admin_headers).json()["id"]
    sh = client.post("/api/admin/shows", json={"event_id": e, "venue_id": v, "starts_at": "2027-01-10T19:00:00+07:00",
                                               "prices": {"VIP": 75000, "REGULAR": 40000}},
                     headers=admin_headers).json()["id"]
    assert client.get(f"/api/shows/{sh}").status_code == 404  # DRAFT is hidden
    client.post(f"/api/admin/shows/{sh}/status", json={"status": "ON_SALE"}, headers=admin_headers)
    detail = client.get(f"/api/shows/{sh}").json()
    assert len(detail["seats"]) == 10 and detail["min_price"] == "40000.00"


def test_public_config_exposes_business_rules(client):
    c = client.get("/api/config").json()
    assert c["hold_minutes"] == get_settings().hold_minutes
