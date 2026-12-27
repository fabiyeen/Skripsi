import threading
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update

from app.config import get_settings
from app.db import SessionLocal
from app.models import Notification, Order, ShowSeat, Ticket
from app.services import booking
from app.services.booking import BookingError, BuyerInput, expire_holds

from .conftest import BUYER, order, pay


def test_happy_path_hold_pay_ticket(client, show):
    seats = [show["seats"][0]["id"], show["seats"][1]["id"]]
    r = order(client, show, seats)
    assert r.status_code == 201, r.text
    code = r.json()["order_code"]
    assert r.json()["payment_url"]

    detail = client.get(f"/api/shows/{show['id']}").json()
    held = {s["id"]: s["status"] for s in detail["seats"]}
    assert held[seats[0]] == held[seats[1]] == "HELD"

    assert pay(client, code).status_code == 200
    o = client.get(f"/api/orders/{code}").json()
    assert o["status"] == "PAID"
    detail = client.get(f"/api/shows/{show['id']}").json()
    assert {s["id"]: s["status"] for s in detail["seats"]}[seats[0]] == "BOOKED"

    with SessionLocal() as db:
        assert len(db.scalars(select(Ticket)).all()) == 2
        n = db.scalars(select(Notification)).one()
        assert n.status == "SENT" and n.sent_at is not None
    assert (Path(get_settings().email_outbox_dir) / f"{code}.eml").exists()


def test_seat_already_taken_returns_409(client, show):
    seat = show["seats"][5]["id"]
    assert order(client, show, [seat]).status_code == 201
    r = order(client, show, [seat, show["seats"][6]["id"]])
    assert r.status_code == 409
    assert r.json()["taken"] == [show["seats"][5]["label"]]
    # the free seat in the failed request was not held
    detail = client.get(f"/api/shows/{show['id']}").json()
    assert {s["id"]: s["status"] for s in detail["seats"]}[show["seats"][6]["id"]] == "AVAILABLE"


def test_concurrent_holds_only_one_wins(show):
    """30 buyers race for the same seat; the row lock lets exactly one through."""
    seat_id = show["seats"][10]["id"]
    results: list[str] = []
    barrier = threading.Barrier(30)

    def attempt(i):
        with SessionLocal() as db:
            barrier.wait()
            try:
                booking.hold_seats(db, get_settings(), show["id"], [seat_id],
                                   BuyerInput(f"Buyer {i}", f"b{i}@example.com", "0812", {}))
                results.append("ok")
            except BookingError as e:
                results.append(str(e.status_code))

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(30)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1
    assert results.count("409") == 29


def _expire(code):
    with SessionLocal() as db:
        o = db.scalars(select(Order).where(Order.order_code == code)).one()
        past = booking.now() - timedelta(seconds=1)
        o.hold_expires_at = past
        db.execute(update(ShowSeat).where(ShowSeat.order_id == o.id).values(hold_expires_at=past))
        db.commit()
        return expire_holds(db)


def test_hold_expiry_releases_seat(client, show):
    seat = show["seats"][3]["id"]
    code = order(client, show, [seat]).json()["order_code"]
    assert _expire(code) == 1
    assert client.get(f"/api/orders/{code}").json()["status"] == "EXPIRED"
    assert order(client, show, [seat], {**BUYER, "email": "other@example.com"}).status_code == 201


def test_expired_hold_is_reusable_before_sweep(client, show, db):
    seat = show["seats"][4]["id"]
    code = order(client, show, [seat]).json()["order_code"]
    past = booking.now() - timedelta(seconds=1)
    db.execute(update(ShowSeat).where(ShowSeat.id == seat).values(hold_expires_at=past))
    db.execute(update(Order).where(Order.order_code == code).values(hold_expires_at=past))
    db.commit()
    assert order(client, show, [seat]).status_code == 201
    assert client.get(f"/api/orders/{code}").json()["status"] == "EXPIRED"


def test_late_payment_rebooks_if_seat_free(client, show):
    code = order(client, show, [show["seats"][7]["id"]]).json()["order_code"]
    _expire(code)
    pay(client, code)
    assert client.get(f"/api/orders/{code}").json()["status"] == "PAID"


def test_late_payment_after_resale_needs_refund(client, show):
    seat = show["seats"][8]["id"]
    code = order(client, show, [seat]).json()["order_code"]
    o = client.get(f"/api/orders/{code}").json()
    ref = o["payment_url"].rsplit("/", 1)[1]
    _expire(code)
    assert order(client, show, [seat], {**BUYER, "email": "x@example.com"}).status_code == 201
    client.post(f"/api/payments/mock/{ref}/success")
    assert client.get(f"/api/orders/{code}").json()["status"] == "REFUND_REQUIRED"


def test_failed_payment_then_retry(client, show):
    code = order(client, show, [show["seats"][9]["id"]]).json()["order_code"]
    pay(client, code, "failure")
    assert client.get(f"/api/orders/{code}").json()["status"] == "PENDING_PAYMENT"
    r = client.post(f"/api/orders/{code}/pay")
    assert r.status_code == 200 and r.json()["payment_url"].endswith("-2")
    pay(client, code)
    assert client.get(f"/api/orders/{code}").json()["status"] == "PAID"


def test_webhook_rejects_bad_signature_and_is_idempotent(client, show):
    code = order(client, show, [show["seats"][11]["id"]]).json()["order_code"]
    ref = client.get(f"/api/orders/{code}").json()["payment_url"].rsplit("/", 1)[1]
    bad = {"gateway_ref": ref, "result": "success", "amount": "100000.00", "signature": "nope"}
    assert client.post("/api/payments/notification", json=bad).status_code == 400
    assert pay(client, code).status_code == 200
    assert pay(client, code).status_code == 200  # duplicate webhook
    with SessionLocal() as db:
        assert len(db.scalars(select(Ticket)).all()) == 1


def test_validation(client, show):
    seats = [s["id"] for s in show["seats"][:11]]
    assert order(client, show, seats).status_code == 422  # max 10 per order
    assert order(client, show, []).status_code == 422
    assert order(client, show, seats[:1], {**BUYER, "phone_wa": ""}).status_code == 422


def test_db_endpoints_are_not_async():
    """Regression guard. Every route uses the blocking SQLAlchemy session, so each must
    be a plain `def` (run in the thread pool). An `async def` webhook froze the server
    under 50 concurrent payments in the load test (bench/README.md)."""
    import inspect

    from fastapi.routing import APIRoute

    from app.main import app

    async_routes = [r.path for r in app.routes
                    if isinstance(r, APIRoute) and inspect.iscoroutinefunction(r.endpoint)]
    assert async_routes == []
