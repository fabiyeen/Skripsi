"""Settings for a serverless host (Vercel): pictures in the database, e-tickets sent
before the webhook is answered, safe start-up on a shared database."""

import io
from decimal import Decimal

import pytest
from fastapi import BackgroundTasks
from PIL import Image
from sqlalchemy import event, select

from app.config import Settings, get_settings
from app.db import engine
from app.main import init_db
from app.models import Notification, UploadedFile, Venue
from app.routers import payments
from app.storage import DatabaseStorage, clean_image

from .conftest import BUYER, order


@pytest.mark.parametrize("given", ["postgres://u:p@h/db?sslmode=require", "postgresql://u:p@h/db?sslmode=require",
                                   "postgresql+psycopg://u:p@h/db?sslmode=require"])
def test_database_url_gets_the_right_driver(given):
    assert Settings(database_url=given).database_url == "postgresql+psycopg://u:p@h/db?sslmode=require"


def test_pictures_can_live_in_the_database(db):
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(buf, "PNG")
    data, ext = clean_image(buf.getvalue(), 8)
    url = DatabaseStorage().save(data, ext)
    name = url.removeprefix("/uploads/")
    f = db.get(UploadedFile, name)
    assert f.content_type == "image/png" and f.data == data
    db.rollback()
    DatabaseStorage().delete(url)
    db.expire_all()
    assert db.get(UploadedFile, name) is None


def test_serverless_sends_tickets_before_answering_the_webhook(client, show, db, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "serverless", True)
    r = order(client, show, [show["seats"][0]["id"]], BUYER)
    ref = r.json()["payment_url"].rsplit("/", 1)[1]
    payload = payments.get_gateway().build_notification(ref, "success", Decimal(show["seats"][0]["price"]))
    bg = BackgroundTasks()
    assert payments.handle_notification(payload, db, s, bg) == {"ok": True}
    assert bg.tasks == []
    assert db.scalars(select(Notification)).one().sent_at is not None


def test_second_start_does_not_alter_tables(db):
    """ALTER TABLE locks a whole table, so it must not run while buyers are ordering."""
    seen = []

    def spy(conn, cursor, statement, *_):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", spy)
    try:
        init_db()
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert seen and not [q for q in seen if q.lstrip().upper().startswith("ALTER")]


def test_demo_data_is_added_once(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "seed_demo_data", True)
    init_db()
    assert len(db.scalars(select(Venue)).all()) == 1
