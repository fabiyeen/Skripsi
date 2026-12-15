"""Live seat map (SSE)."""
import json

from app.routers import live

from .conftest import order


def _events(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line and not line.startswith(":"))
        if "event" in lines:
            out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_stream_sends_full_snapshot_then_closes(client, show, monkeypatch):
    monkeypatch.setattr(live, "STREAM_MAX_SECONDS", 0)  # send the snapshot, then end
    live._cache.clear()
    seat = show["seats"][0]["id"]
    assert order(client, show, [seat]).status_code == 201
    r = client.get(f"/api/shows/{show['id']}/live")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    (name, data), = _events(r.text)
    assert name == "seats" and data["full"] is True
    assert data["seats"][seat] == "HELD"
    assert len(data["seats"]) == len(show["seats"])


def test_stream_unknown_show_is_404(client):
    assert client.get("/api/shows/not-a-uuid/live").status_code == 404
    assert client.get("/api/shows/00000000-0000-0000-0000-000000000000/live").status_code == 404


def test_diff_only_changed_seats():
    assert live.diff({"a": "AVAILABLE", "b": "HELD"}, {"a": "BOOKED", "b": "HELD"}) == {"a": "BOOKED"}
