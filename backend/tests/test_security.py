"""Security fixes from the December 2026 review (docs/security.md)."""

import csv
import io

import pytest

from app.config import Settings, get_settings, is_production, production_problems
from app.main import check_security
from app.routers.admin import _csv_safe

from .conftest import BUYER, order, pay


def _seats(show, n, offset=0):
    free = [s["id"] for s in show["seats"] if s["status"] == "AVAILABLE"]
    return free[offset:offset + n]


# ---------- abuse limits ----------

def test_one_ip_cannot_hold_every_seat(client, show, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "rate_limit_enabled", True)
    monkeypatch.setattr(s, "orders_per_ip_per_10min", 3)
    codes = []
    for i in range(3):
        buyer = {**BUYER, "email": f"bot{i}@example.com"}
        r = order(client, show, _seats(show, 1, offset=i), buyer)
        assert r.status_code == 201, r.text
        codes.append(r.json()["order_code"])
    r = order(client, show, _seats(show, 1, offset=5), {**BUYER, "email": "bot9@example.com"})
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_one_email_has_limited_unpaid_orders(client, show, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "max_active_orders_per_email", 2)
    assert order(client, show, _seats(show, 1, 0)).status_code == 201
    second = order(client, show, _seats(show, 1, 1))
    assert second.status_code == 201
    r = order(client, show, _seats(show, 1, 2))
    assert r.status_code == 429 and "belum dibayar" in r.json()["detail"]
    # Paying one order frees a slot.
    assert pay(client, second.json()["order_code"]).status_code == 200
    assert order(client, show, _seats(show, 1, 3)).status_code == 201


def test_order_page_reads_are_limited(client, show, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "rate_limit_enabled", True)
    monkeypatch.setattr(s, "order_reads_per_ip_per_min", 5)
    for _ in range(5):
        assert client.get("/api/orders/TTXXXXXX").status_code == 404
    assert client.get("/api/orders/TTXXXXXX").status_code == 429


def test_login_guessing_is_limited(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "rate_limit_enabled", True)
    monkeypatch.setattr(s, "logins_per_ip_per_15min", 3)
    for _ in range(3):
        r = client.post("/api/admin/login", json={"email": s.bootstrap_admin_email, "password": "wrong"})
        assert r.status_code == 401
    r = client.post("/api/admin/login", json={"email": s.bootstrap_admin_email, "password": "wrong"})
    assert r.status_code == 429


def test_forwarded_ip_only_trusted_when_configured(client, show, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "rate_limit_enabled", True)
    monkeypatch.setattr(s, "order_reads_per_ip_per_min", 2)
    # Not behind a proxy: a faked X-Forwarded-For must not give a fresh allowance.
    for i in range(2):
        client.get("/api/orders/TTXXXXXX", headers={"X-Forwarded-For": f"10.0.0.{i}"})
    assert client.get("/api/orders/TTXXXXXX", headers={"X-Forwarded-For": "10.0.0.99"}).status_code == 429
    # Behind one proxy hop: the proxy's last entry is the visitor.
    monkeypatch.setattr(s, "trusted_proxy_hops", 1)
    h = {"X-Forwarded-For": "6.6.6.6, 203.0.113.7"}
    assert client.get("/api/orders/TTXXXXXX", headers=h).status_code == 404
    assert client.get("/api/orders/TTXXXXXX", headers=h).status_code == 404
    assert client.get("/api/orders/TTXXXXXX", headers=h).status_code == 429
    h2 = {"X-Forwarded-For": "6.6.6.6, 203.0.113.8"}
    assert client.get("/api/orders/TTXXXXXX", headers=h2).status_code == 404


# ---------- input validation ----------

@pytest.mark.parametrize("name", ["Budi\nBcc: x@evil.test", "Budi\r\nX", "Bu\x00di"])
def test_buyer_name_without_control_characters(client, show, name):
    r = order(client, show, _seats(show, 1), {**BUYER, "full_name": name})
    assert r.status_code == 422


def test_extra_fields_have_size_limits(client, show):
    r = client.post("/api/orders", json={"show_id": show["id"], "show_seat_ids": _seats(show, 1),
                                         "buyer": BUYER, "extra_fields": {"x": "a" * 5000}})
    assert r.status_code == 422


# ---------- CSV export cannot run formulas in Excel ----------

def test_csv_formula_cells_are_neutralised():
    assert _csv_safe("=HYPERLINK(\"http://evil\",\"klik\")").startswith("'=")
    assert _csv_safe("@SUM(A1)") == "'@SUM(A1)"
    assert _csv_safe("-2+3+cmd|' /C calc'!A0").startswith("'")
    assert _csv_safe("+62 812-3456-7890") == "+62 812-3456-7890"
    assert _csv_safe("Budi Santoso") == "Budi Santoso"


def test_csv_export_escapes_buyer_name(client, show, admin_headers):
    r = order(client, show, _seats(show, 1), {**BUYER, "full_name": "=1+1"})
    assert r.status_code == 201
    csv_text = client.get(f"/api/admin/shows/{show['id']}/orders.csv", headers=admin_headers).text
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows[0]["name"] == "'=1+1"


# ---------- production safety ----------

def test_defaults_are_refused_in_production():
    s = Settings(app_env="production")
    problems = " ".join(production_problems(s))
    for key in ("JWT_SECRET", "TICKET_SECRET", "BOOTSTRAP_ADMIN_PASSWORD", "PAYMENT_GATEWAY=mock"):
        assert key in problems


def test_strong_production_settings_pass():
    s = Settings(app_env="production", jwt_secret="j" * 40, ticket_secret="t" * 40,
                 bootstrap_admin_password="a-long-and-new-password", payment_gateway="midtrans",
                 midtrans_server_key="SB-Mid-server-x", cors_origins=["https://tiket.example.com"])
    assert production_problems(s) == []


def test_https_frontend_counts_as_production():
    assert is_production(Settings(frontend_url="https://tiket.example.com"))
    assert not is_production(Settings(frontend_url="http://192.168.1.5:3000"))


def test_server_refuses_to_start_in_production_with_defaults(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "app_env", "production")
    with pytest.raises(RuntimeError, match="admin123|JWT_SECRET"):
        check_security()


def test_security_headers(client):
    r = client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
