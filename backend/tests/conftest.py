import os
import tempfile

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/tiket_test")
os.environ["RUN_BACKGROUND_JOBS"] = "false"
os.environ["PAYMENT_GATEWAY"] = "mock"
os.environ["EMAIL_BACKEND"] = "console"
os.environ["EMAIL_OUTBOX_DIR"] = tempfile.mkdtemp(prefix="outbox-")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="uploads-")
# Abuse limits are off for the normal tests (they place many orders from one "IP" and
# one email); tests/test_security.py switches them on.
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["MAX_ACTIVE_ORDERS_PER_EMAIL"] = "0"
os.environ.pop("APP_ENV", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app, init_db  # noqa: E402
from app.ratelimit import limiter  # noqa: E402
from app.seed import main as seed  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    init_db()
    seed()
    limiter.reset()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


@pytest.fixture
def admin_headers(client):
    s = get_settings()
    r = client.post("/api/admin/login", json={"email": s.bootstrap_admin_email,
                                              "password": s.bootstrap_admin_password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def show(client):
    shows = client.get("/api/shows").json()
    return client.get(f"/api/shows/{shows[0]['id']}").json()


BUYER = {"full_name": "Budi Santoso", "email": "budi@example.com", "phone_wa": "081234567890"}


def order(client, show, seat_ids, buyer=BUYER):
    return client.post("/api/orders", json={"show_id": show["id"], "show_seat_ids": seat_ids, "buyer": buyer})


def pay(client, order_code, result="success"):
    o = client.get(f"/api/orders/{order_code}").json()
    ref = o["payment_url"].rsplit("/", 1)[1]
    return client.post(f"/api/payments/mock/{ref}/{result}")


