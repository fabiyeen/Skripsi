"""Live seat map: pushes seat status changes to open booking pages with
Server-Sent Events (SSE), so buyers see a seat turn "sedang dipesan" or
"terjual" within about a second, without reloading the page.

How it works: one small query per show per second at most (shared by every
viewer of that show through a short cache), compared with what each viewer
last received; only seats whose status changed are sent. A connection closes
itself after a few minutes and the browser reconnects on its own (EventSource
does that), which also gives the viewer a fresh full snapshot.

SSE instead of WebSockets: plain HTTP, works through most proxies and free
hosts, reconnects by itself, and the browser only needs to listen.
"""

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..db import SessionLocal
from ..models import SeatStatus, Show, ShowSeat, ShowStatus

router = APIRouter(prefix="/api", tags=["public"])

SNAPSHOT_TTL = 1.0         # seconds a snapshot is shared between viewers of one show
TICK_SECONDS = 1.0         # how often each stream checks for changes
HEARTBEAT_SECONDS = 15     # comment line so proxies don't close an idle stream
STREAM_MAX_SECONDS = 240   # then the browser reconnects with a full snapshot (Vercel cuts requests at 300 s)
MAX_STREAMS = 500          # protects the server; extra viewers fall back to polling

_cache: dict[uuid.UUID, tuple[float, dict[str, str] | None]] = {}
_locks: dict[uuid.UUID, asyncio.Lock] = {}
_active = 0


def load_statuses(show_id: uuid.UUID) -> dict[str, str] | None:
    """{show_seat_id: status} for a public show, or None if it isn't public.
    An expired hold counts as AVAILABLE, like everywhere else in the API."""
    with SessionLocal() as db:
        show = db.get(Show, show_id)
        if show is None or show.status == ShowStatus.DRAFT:
            return None
        now = datetime.now(timezone.utc)
        rows = db.execute(select(ShowSeat.id, ShowSeat.status, ShowSeat.hold_expires_at)
                          .where(ShowSeat.show_id == show_id)).all()
    return {
        str(i): SeatStatus.AVAILABLE if st == SeatStatus.HELD and exp is not None and exp <= now else str(st)
        for i, st, exp in rows
    }


async def snapshot(show_id: uuid.UUID) -> dict[str, str] | None:
    lock = _locks.setdefault(show_id, asyncio.Lock())
    async with lock:
        cached = _cache.get(show_id)
        if cached and time.monotonic() - cached[0] < SNAPSHOT_TTL:
            return cached[1]
        data = await asyncio.to_thread(load_statuses, show_id)
        if data is None:  # don't keep entries for shows that aren't public
            _cache.pop(show_id, None)
            _locks.pop(show_id, None)
        else:
            _cache[show_id] = (time.monotonic(), data)
        return data


def diff(old: dict[str, str], new: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in new.items() if old.get(k) != v}


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


@router.get("/shows/{show_id}/live")
async def live_seats(show_id: str, request: Request):
    """text/event-stream. Events: `seats` with {"full": bool, "seats": {id: status}}
    (full=true on connect, then only changed seats) and `closed` if the show stops
    being public. Listen with `new EventSource(url)`."""
    global _active
    try:
        sid = uuid.UUID(show_id)
    except ValueError:
        raise HTTPException(404, "Pertunjukan tidak ditemukan")
    # Read fresh, not from the shared cache: the page has just loaded the seats, and a
    # cached copy up to a second older would show a seat sold in between as free again.
    first = await asyncio.to_thread(load_statuses, sid)
    if first is None:
        raise HTTPException(404, "Pertunjukan tidak ditemukan")
    if _active >= MAX_STREAMS:
        raise HTTPException(503, "Terlalu banyak koneksi, coba lagi")

    async def events():
        global _active
        _active += 1
        try:
            yield "retry: 3000\n\n"
            yield sse("seats", {"full": True, "seats": first})
            last, started = first, time.monotonic()
            last_sent = started
            while time.monotonic() - started < STREAM_MAX_SECONDS:
                await asyncio.sleep(TICK_SECONDS)
                if await request.is_disconnected():
                    break
                cur = await snapshot(sid)
                if cur is None:
                    yield sse("closed", {})
                    break
                changed = diff(last, cur)
                if changed:
                    yield sse("seats", {"full": False, "seats": changed})
                    last, last_sent = cur, time.monotonic()
                elif time.monotonic() - last_sent > HEARTBEAT_SECONDS:
                    yield ": ping\n\n"
                    last_sent = time.monotonic()
        finally:
            _active -= 1

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
