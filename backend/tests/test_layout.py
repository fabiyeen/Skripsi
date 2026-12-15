"""Drawn seat layouts (venue editor) and seat classes per show."""

import math
from decimal import Decimal

from sqlalchemy import text

from app.db import engine
from app.main import init_db

from .conftest import order, pay


def _arc_seats(prefix="b1", rows="AB", n=6, cls="Reguler", section=""):
    """Seats like the editor makes for a curved block."""
    out = []
    for r, row in enumerate(rows):
        radius = 300 + r * 36
        for c in range(n):
            a = (c - (n - 1) / 2) * 0.1
            out.append({"key": f"{prefix}:{r}:{c}", "section": section, "row_label": row, "seat_number": c + 1,
                        "seat_class": cls, "x": radius * math.sin(a), "y": radius * math.cos(a) - 300,
                        "rotation": -math.degrees(a)})
    return out


DOC = {"version": 1, "stage": {"x": 0, "y": -90, "w": 300, "h": 40, "label": "PANGGUNG"},
       "classes": [{"name": "Reguler", "color": "#3f7a5c"}, {"name": "Balkon", "color": "#4f73b3"}],
       "blocks": [], "labels": [{"id": "t1", "x": 0, "y": 200, "text": "PINTU MASUK"}]}


def _venue(client, h, seats, name="Teater Lengkung"):
    r = client.post("/api/admin/venues/layout", headers=h,
                    json={"name": name, "address": None, "layout": DOC, "seats": seats})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _show(client, h, venue_id, prices):
    ev = client.post("/api/admin/events", headers=h, json={"title": "Lakon Uji"}).json()["id"]
    r = client.post("/api/admin/shows", headers=h, json={"event_id": ev, "venue_id": venue_id,
                                                         "starts_at": "2027-01-10T12:00:00Z", "prices": prices})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert client.post(f"/api/admin/shows/{sid}/status", headers=h, json={"status": "ON_SALE"}).status_code == 200
    return client.get(f"/api/shows/{sid}").json()


def test_drawn_venue_reaches_the_buyer_map(client, admin_headers):
    seats = _arc_seats() + _arc_seats("b2", "P", 4, "Balkon")
    vid = _venue(client, admin_headers, seats)
    v = client.get(f"/api/admin/venues/{vid}", headers=admin_headers).json()
    assert v["seat_count"] == 16 and v["layout"]["stage"]["label"] == "PANGGUNG" and v["locked_keys"] == []

    show = _show(client, admin_headers, vid, {"Reguler": 5000, "Balkon": 10000})
    by_label = {s["label"]: s for s in show["seats"]}
    a1 = by_label["A1"]
    assert a1["x"] < 0 and a1["rotation"] > 0 and a1["class_color"] == "#3f7a5c"
    assert by_label["P1"]["seat_class"] == "Balkon" and Decimal(by_label["P1"]["price"]) == 10000
    assert show["layout"]["labels"][0]["text"] == "PINTU MASUK"
    assert Decimal(show["min_price"]) == 5000


def test_duplicate_labels_are_refused(client, admin_headers):
    seats = _arc_seats() + _arc_seats("b2", "A", 2)  # second block reuses A1, A2
    r = client.post("/api/admin/venues/layout", headers=admin_headers,
                    json={"name": "X", "layout": DOC, "seats": seats})
    assert r.status_code == 422 and "A1" in r.json()["detail"]


def test_redraw_protects_seats_in_orders(client, admin_headers):
    vid = _venue(client, admin_headers, _arc_seats())
    show = _show(client, admin_headers, vid, {"Reguler": 50000})
    a1 = next(s for s in show["seats"] if s["label"] == "A1")
    code = order(client, show, [a1["id"]]).json()["order_code"]
    pay(client, code)
    url = f"/api/admin/venues/{vid}/layout"
    base = _arc_seats()
    assert client.get(f"/api/admin/venues/{vid}", headers=admin_headers).json()["locked_keys"] == ["b1:0:0"]

    # removing the sold seat: refused
    r = client.put(url, headers=admin_headers, json={"name": "T", "layout": DOC, "seats": base[1:]})
    assert r.status_code == 409 and "A1" in r.json()["detail"]
    # renumbering it: refused
    moved = [dict(s) for s in base]
    moved[0]["seat_number"] = 99
    assert client.put(url, headers=admin_headers, json={"name": "T", "layout": DOC, "seats": moved}).status_code == 409

    # moving it, removing an unsold seat and adding a new class of seats: fine
    moved = [dict(s) for s in base if s["key"] != "b1:1:5"]
    moved[0]["x"] += 40
    extra = _arc_seats("b9", "Z", 3, "Balkon")
    r = client.put(url, headers=admin_headers, json={"name": "T", "layout": DOC, "seats": moved + extra})
    assert r.status_code == 200, r.text
    assert any("Balkon" in n for n in r.json()["notes"])

    after = client.get(f"/api/shows/{show['id']}").json()
    labels = {s["label"]: s for s in after["seats"]}
    assert "B6" not in labels and "Z3" in labels
    assert labels["A1"]["id"] == a1["id"] and labels["A1"]["status"] == "BOOKED"
    assert labels["A1"]["x"] == a1["x"] + 40
    # the new Balkon seats got a class with a usable price, and can be booked
    assert Decimal(labels["Z1"]["price"]) > 0
    assert order(client, after, [labels["Z1"]["id"]]).status_code == 201
    # the paid order is untouched
    o = client.get(f"/api/orders/{code}").json()
    assert o["status"] == "PAID" and Decimal(o["total_amount"]) == 50000


def test_swap_labels_in_one_save(client, admin_headers):
    vid = _venue(client, admin_headers, _arc_seats(rows="A", n=2))
    seats = _arc_seats(rows="A", n=2)
    seats[0]["seat_number"], seats[1]["seat_number"] = 2, 1
    r = client.put(f"/api/admin/venues/{vid}/layout", headers=admin_headers,
                   json={"name": "T", "layout": DOC, "seats": seats})
    assert r.status_code == 200, r.text


def test_show_classes_rename_add_move_and_price(client, show, admin_headers):
    h = admin_headers
    url = f"/api/admin/shows/{show['id']}/classes"
    data = client.get(url, headers=h).json()
    classes = {c["seat_class"]: c for c in data["show"]["prices"]}
    assert set(classes) == {"REGULAR", "VIP"}
    vip_seats = [s for s in data["seats"] if s["seat_class"] == "VIP"]
    reg_seats = [s for s in data["seats"] if s["seat_class"] == "REGULAR"]

    # a buyer holds a VIP seat at the old price
    held = order(client, show, [vip_seats[0]["id"]]).json()

    body = {
        "classes": [
            {"id": classes["VIP"]["id"], "key": classes["VIP"]["id"], "name": "Platinum", "color": "#b8923f", "price": 125000},
            {"id": classes["REGULAR"]["id"], "key": classes["REGULAR"]["id"], "name": "Reguler", "color": "#3f7a5c", "price": 5000},
            {"key": "new-1", "name": "Pelajar", "color": "#4f73b3", "price": 10000},
        ],
        "assign": {s["id"]: "new-1" for s in reg_seats[-4:]},
    }
    r = client.put(url, headers=h, json=body)
    assert r.status_code == 200, r.text
    got = {p["seat_class"]: (Decimal(p["price"]), p["seats"]) for p in r.json()["prices"]}
    assert got == {"Platinum": (125000, 24), "Reguler": (5000, 68), "Pelajar": (10000, 4)}

    public = {s["id"]: s for s in client.get(f"/api/shows/{show['id']}").json()["seats"]}
    assert public[reg_seats[-1]["id"]]["seat_class"] == "Pelajar"
    assert Decimal(public[reg_seats[-1]["id"]]["price"]) == 10000
    assert public[vip_seats[1]["id"]]["seat_class"] == "Platinum"
    # held order keeps its price
    assert Decimal(client.get(f"/api/orders/{held['order_code']}").json()["total_amount"]) == 100000
    # the other show of the same venue keeps its own classes
    other = [s for s in client.get("/api/shows").json() if s["id"] != show["id"]][0]
    other_classes = {s["seat_class"] for s in client.get(f"/api/shows/{other['id']}").json()["seats"]}
    assert other_classes == {"REGULAR", "VIP"}

    # a held seat cannot change class
    body2 = {"classes": [{"id": p["id"], "key": p["id"], "name": p["seat_class"], "color": p["color"], "price": p["price"]}
                         for p in r.json()["prices"]]}
    pel = next(c for c in body2["classes"] if c["name"] == "Pelajar")
    body2["assign"] = {vip_seats[0]["id"]: pel["key"]}
    r2 = client.put(url, headers=h, json=body2)
    assert r2.status_code == 409 and vip_seats[0]["label"] in r2.json()["detail"]

    # a class that still has seats cannot be deleted
    body3 = {"classes": [c for c in body2["classes"] if c["name"] != "Pelajar"], "assign": {}}
    assert client.put(url, headers=h, json=body3).status_code == 422
    # ...unless its seats move first (in the same save)
    reg = next(c for c in body2["classes"] if c["name"] == "Reguler")
    body3["assign"] = {s["id"]: reg["key"] for s in reg_seats[-4:]}
    r3 = client.put(url, headers=h, json=body3)
    assert r3.status_code == 200, r3.text
    assert {p["seat_class"] for p in r3.json()["prices"]} == {"Platinum", "Reguler"}

    # the price box takes any whole rupiah (the bug that started this)
    r4 = client.put(f"/api/admin/shows/{show['id']}/prices", headers=h, json={"prices": {"Reguler": 50000}})
    assert r4.status_code == 200


def test_names_must_be_unique(client, show, admin_headers):
    url = f"/api/admin/shows/{show['id']}/classes"
    p = client.get(url, headers=admin_headers).json()["show"]["prices"]
    body = {"classes": [{"id": x["id"], "key": x["id"], "name": "Sama", "color": "#3f7a5c", "price": 1000} for x in p]}
    assert client.put(url, headers=admin_headers, json=body).status_code == 422


def test_upgrade_from_database_before_the_editor(client, show):
    """Fabian's local database was made by the previous version: no positions, no
    classes per show. Starting the new version must upgrade it by itself."""
    before = {s["id"]: s for s in client.get(f"/api/shows/{show['id']}").json()["seats"]}
    with engine.begin() as c:
        c.execute(text("ALTER TABLE show_seats DROP COLUMN class_id"))
        c.execute(text("DROP TABLE show_classes"))
        c.execute(text("ALTER TABLE seats DROP COLUMN x, DROP COLUMN y, DROP COLUMN rotation, DROP COLUMN layout_key"))
        c.execute(text("ALTER TABLE seats ALTER COLUMN seat_class TYPE VARCHAR(20)"))
        c.execute(text("ALTER TABLE venues DROP COLUMN layout"))
    init_db()
    init_db()  # twice: must be safe to run on every start
    after = {s["id"]: s for s in client.get(f"/api/shows/{show['id']}").json()["seats"]}
    assert after.keys() == before.keys()
    for sid, s in after.items():
        assert (s["label"], s["seat_class"], s["price"]) == (before[sid]["label"], before[sid]["seat_class"], before[sid]["price"])
        assert s["class_id"] is not None
    # same rows as the old map: A in front, numbers left to right, centre aisle
    a1, a12, h1 = (next(s for s in after.values() if s["label"] == x) for x in ("A1", "A12", "H1"))
    assert a1["x"] < a12["x"] and a1["y"] < h1["y"]
    assert order(client, show, [a1["id"]]).status_code == 201


def test_venue_default_prices_per_class(client, admin_headers):
    """Prices set on the venue drawing prefill new shows; a show can still override."""
    doc = {**DOC, "classes": [{"name": "Gold", "color": "#c9a24a", "price": 125000},
                              {"name": "Silver", "color": "#8f9aa6", "price": 100000},
                              {"name": "Bronze", "color": "#a0663a"}]}
    seats = _arc_seats(rows="A", n=4, cls="Gold") + _arc_seats("b2", "K", 4, "Silver") + _arc_seats("b3", "Z", 2, "Bronze")
    r = client.post("/api/admin/venues/layout", headers=admin_headers, json={"name": "GKJ", "layout": doc, "seats": seats})
    vid = r.json()["id"]
    v = next(x for x in client.get("/api/admin/venues", headers=admin_headers).json() if x["id"] == vid)
    assert v["class_prices"] == {"Gold": "125000", "Silver": "100000"}

    ev = client.post("/api/admin/events", headers=admin_headers, json={"title": "X"}).json()["id"]
    body = {"event_id": ev, "venue_id": vid, "starts_at": "2027-01-10T12:00:00Z"}
    # Bronze has no venue price and no site default: refused with a clear message
    r = client.post("/api/admin/shows", headers=admin_headers, json=body)
    assert r.status_code == 422 and "Bronze" in r.json()["detail"]
    # only Bronze typed; Gold and Silver come from the venue; Silver overridden
    r = client.post("/api/admin/shows", headers=admin_headers, json={**body, "prices": {"Bronze": 75000, "Silver": 90000}})
    assert r.status_code == 201, r.text
    d = client.get(f"/api/admin/shows/{r.json()['id']}/detail", headers=admin_headers).json()
    assert {p["seat_class"]: Decimal(p["price"]) for p in d["prices"]} == {"Gold": 125000, "Silver": 90000, "Bronze": 75000}
