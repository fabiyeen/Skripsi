"""Admin CMS: productions, schedules, prices, pictures, site content."""

import io
from decimal import Decimal

from PIL import Image

from .conftest import order, pay


def _png(w=40, h=60, color=(200, 160, 70)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def _upload(client, headers, data: bytes, name="poster.png"):
    return client.post("/api/admin/uploads", headers=headers, files={"file": (name, data, "image/png")})


def test_cms_requires_login(client, show):
    assert client.put(f"/api/admin/shows/{show['id']}/prices", json={"prices": {"VIP": 1}}).status_code == 401
    assert client.post("/api/admin/uploads", files={"file": ("a.png", _png(), "image/png")}).status_code == 401


def test_price_change_does_not_touch_held_or_paid_orders(client, show, admin_headers):
    vip = [s for s in show["seats"] if s["seat_class"] == "VIP"]
    paid_code = order(client, show, [vip[0]["id"]]).json()["order_code"]
    pay(client, paid_code)
    held = order(client, show, [vip[1]["id"]]).json()
    assert Decimal(held["total_amount"]) == Decimal("100000")

    r = client.put(f"/api/admin/shows/{show['id']}/prices", headers=admin_headers,
                   json={"prices": {"VIP": 150000, "REGULAR": 60000}})
    assert r.status_code == 200, r.text
    got = {p["seat_class"]: Decimal(p["price"]) for p in r.json()["prices"]}
    assert got == {"VIP": Decimal("150000"), "REGULAR": Decimal("60000")}

    # existing orders keep their price
    assert Decimal(client.get(f"/api/orders/{paid_code}").json()["total_amount"]) == Decimal("100000")
    assert Decimal(client.get(f"/api/orders/{held['order_code']}").json()["total_amount"]) == Decimal("100000")
    # the held order can still be paid at the old price
    assert pay(client, held["order_code"]).status_code == 200
    assert client.get(f"/api/orders/{held['order_code']}").json()["status"] == "PAID"
    # new buyers pay the new price
    new = order(client, show, [vip[2]["id"]]).json()
    assert Decimal(new["total_amount"]) == Decimal("150000")
    # the other show is untouched
    other = [s for s in client.get("/api/shows").json() if s["id"] != show["id"]][0]
    assert Decimal(other["min_price"]) == Decimal("50000")


def test_price_validation(client, show, admin_headers):
    url = f"/api/admin/shows/{show['id']}/prices"
    assert client.put(url, headers=admin_headers, json={"prices": {"VIP": 0}}).status_code == 422
    assert client.put(url, headers=admin_headers, json={"prices": {"BALKON": 1000}}).status_code == 422


def test_create_edit_delete_show_and_event(client, admin_headers):
    venue = client.get("/api/admin/venues", headers=admin_headers).json()[0]
    assert venue["seat_classes"] == ["REGULAR", "VIP"]
    ev = client.post("/api/admin/events", headers=admin_headers,
                     json={"title": "Suaka Hijau", "description": "Sinopsis\nbaris dua"}).json()["id"]
    r = client.post("/api/admin/shows", headers=admin_headers,
                    json={"event_id": ev, "venue_id": venue["id"], "starts_at": "2027-01-20T19:30:00+07:00"})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]

    r = client.patch(f"/api/admin/shows/{sid}", headers=admin_headers, json={"starts_at": "2027-01-21T19:30:00+07:00"})
    assert r.status_code == 200 and r.json()["starts_at"].startswith("2027-01-21T12:30")
    assert client.patch(f"/api/admin/shows/{sid}", headers=admin_headers,
                        json={"sales_open_at": "2027-01-10T00:00:00+07:00",
                              "sales_close_at": "2027-01-01T00:00:00+07:00"}).status_code == 422

    r = client.patch(f"/api/admin/events/{ev}", headers=admin_headers, json={"description": "Sinopsis baru"})
    assert r.status_code == 200
    detail = client.get(f"/api/admin/events/{ev}", headers=admin_headers).json()
    assert detail["description"] == "Sinopsis baru" and len(detail["shows"]) == 1

    assert client.delete(f"/api/admin/events/{ev}", headers=admin_headers).status_code == 409  # has a show
    assert client.delete(f"/api/admin/shows/{sid}", headers=admin_headers).status_code == 200
    assert client.delete(f"/api/admin/events/{ev}", headers=admin_headers).status_code == 200
    assert client.get(f"/api/admin/events/{ev}", headers=admin_headers).status_code == 404


def test_cannot_delete_show_with_orders(client, show, admin_headers):
    order(client, show, [show["seats"][0]["id"]])
    assert client.delete(f"/api/admin/shows/{show['id']}", headers=admin_headers).status_code == 409


def test_upload_poster_shows_on_public_page(client, show, admin_headers):
    r = _upload(client, admin_headers, _png())
    assert r.status_code == 201, r.text
    url = r.json()["url"]
    assert url.startswith("/uploads/") and url.endswith(".png")
    assert client.get(url).status_code == 200  # served by the backend

    client.patch(f"/api/admin/events/{show['event_id']}", headers=admin_headers, json={"poster_url": url})
    assert client.get(f"/api/shows/{show['id']}").json()["poster_url"] == url

    # replacing the poster deletes the old file
    url2 = _upload(client, admin_headers, _png(color=(10, 80, 40))).json()["url"]
    client.patch(f"/api/admin/events/{show['event_id']}", headers=admin_headers, json={"poster_url": url2})
    assert client.get(url).status_code == 404
    assert client.get(url2).status_code == 200


def test_upload_rejects_non_images(client, admin_headers):
    r = _upload(client, admin_headers, b"<script>alert(1)</script>", name="x.png")
    assert r.status_code == 422


def test_jpeg_upload_is_shrunk(client, admin_headers):
    buf = io.BytesIO()
    Image.new("RGB", (3000, 1500), (0, 0, 0)).save(buf, "JPEG")
    url = client.post("/api/admin/uploads", headers=admin_headers,
                      files={"file": ("big.jpg", buf.getvalue(), "image/jpeg")}).json()["url"]
    img = Image.open(io.BytesIO(client.get(url).content))
    assert url.endswith(".jpg") and max(img.size) == 2000


def test_site_settings_and_default_prices(client, admin_headers):
    cfg = client.get("/api/config").json()
    assert cfg["hero_image_url"] == ""
    hero = _upload(client, admin_headers, _png(800, 400)).json()["url"]
    r = client.put("/api/admin/site", headers=admin_headers,
                   json={"hero_image_url": hero, "theater_tagline": "Tagline baru",
                         "default_seat_prices": {"REGULAR": 75000, "VIP": 125000}})
    assert r.status_code == 200, r.text
    cfg = client.get("/api/config").json()
    assert cfg["hero_image_url"] == hero and cfg["theater_tagline"] == "Tagline baru"

    # new shows use the CMS default prices
    venue = client.get("/api/admin/venues", headers=admin_headers).json()[0]
    ev = client.post("/api/admin/events", headers=admin_headers, json={"title": "X"}).json()["id"]
    sid = client.post("/api/admin/shows", headers=admin_headers,
                      json={"event_id": ev, "venue_id": venue["id"], "starts_at": "2027-02-01T19:00:00+07:00"}).json()["id"]
    d = client.get(f"/api/admin/shows/{sid}/detail", headers=admin_headers).json()
    assert {p["seat_class"]: Decimal(p["price"]) for p in d["prices"]} == {"REGULAR": Decimal("75000"), "VIP": Decimal("125000")}

    # clearing falls back to .env
    client.put("/api/admin/site", headers=admin_headers, json={"theater_tagline": "", "hero_image_url": None})
    cfg = client.get("/api/config").json()
    assert cfg["hero_image_url"] == "" and cfg["theater_tagline"] != "Tagline baru"
    assert client.get(hero).status_code == 404
