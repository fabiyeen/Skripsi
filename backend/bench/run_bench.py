"""Performance and correctness benchmark for the thesis (Bab IV).

What it measures
----------------
1. Metric 1, order processing time, exactly as the system defines it:
       t0 = payments.settled_at   (verified gateway webhook applied)
       t1 = notifications.sent_at (e-ticket email handed to the mail server)
   Each virtual buyer creates an order (1-4 seats) and the "gateway" then sends a
   signed settlement webhook to POST /api/payments/notification, like Midtrans
   would. This is repeated at several concurrency levels (how many buyers pay at
   the same moment) and with three e-mail set-ups:
       file       EMAIL_BACKEND=console, .eml written to disk (no network)
       smtp       real SMTP code path to a local mail sink
       smtp500    same, but the sink waits 500 ms per message (slow provider)
   It also records the API response times seen by the client.
2. Double booking: K buyers request the same seat at the same moment
   (K = 2..200, many trials). Exactly one may win.
3. Overlapping multi-seat race: buyers grab random pairs of adjacent seats
   from a block of 6; checks no seat is ever in two live orders and that the
   ordered row locking never deadlocks.
4. Duplicate webhooks: the same settlement is delivered 5 times concurrently;
   exactly one e-ticket email may be sent per order.

Every scenario starts from an empty database (tiket_bench) and a fresh backend
process (uvicorn, 1 worker, the same code that runs in production).

Usage (from backend/, Postgres running, venv active):
    createdb -h localhost -U postgres tiket_bench     # once
    pip install -r bench/requirements.txt              # once
    python -m bench.run_bench                          # full run, ~10-15 min
    python -m bench.run_bench --quick                  # smoke test, ~1 min
    python -m bench.make_report                        # tables + charts
Results go to bench/results/<timestamp>/.
"""

import argparse
import asyncio
import json
import os
import platform
import random
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
BACKEND_DIR = BENCH_DIR.parent
DB_URL = os.environ.get("BENCH_DATABASE_URL",
                        "postgresql+psycopg://postgres:postgres@localhost:5432/tiket_bench")
JWT_SECRET = "bench-secret-not-for-production-000000000000"
PORT = int(os.environ.get("BENCH_PORT", "8001"))
SMTP_PORT = 2525
BASE = f"http://127.0.0.1:{PORT}"

# The runner talks to the same database as the server under test.
os.environ["DATABASE_URL"] = DB_URL
os.environ["JWT_SECRET"] = JWT_SECRET
os.environ["PAYMENT_GATEWAY"] = "mock"
# The benchmark is one machine playing many buyers, so the per-IP/per-email abuse
# limits would stop it; they are switched off for the measurement only.
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["MAX_ACTIVE_ORDERS_PER_EMAIL"] = "0"

import httpx  # noqa: E402
from sqlalchemy import func, select, text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import init_db  # noqa: E402
from app.models import (  # noqa: E402
    Event, Notification, NotificationStatus, Seat, Show, ShowSeat, ShowStatus, Venue,
)
from app.payments.mock import MockGateway  # noqa: E402

SCENARIO_TIMEOUT = 180
LOG_DIR: Path | None = None
ROWS, COLS = 30, 30  # 900-seat venue so even the largest run never runs out of seats


# --------------------------------------------------------------------------- setup

def reset_db(n_shows: int) -> list[str]:
    """Empty database with one 900-seat venue and n_shows shows on sale."""
    Base.metadata.drop_all(engine)
    init_db()
    s = get_settings()
    with SessionLocal() as db:
        venue = Venue(name="Gedung Uji Beban", address="-")
        db.add(venue)
        for r in range(ROWS):
            for c in range(1, COLS + 1):
                db.add(Seat(venue=venue, row_label=f"R{r + 1:02d}", seat_number=c, seat_class="REGULAR"))
        event = Event(title="Produksi Uji Beban", description="benchmark")
        db.add(event)
        db.flush()
        ids = []
        start = datetime.now(timezone.utc).replace(microsecond=0)
        for i in range(n_shows):
            show = Show(event=event, venue=venue, starts_at=start.replace(year=start.year + 1),
                        status=ShowStatus.ON_SALE)
            db.add(show)
            db.flush()
            db.add_all([ShowSeat(show_id=show.id, seat_id=seat.id, price=s.seat_prices["REGULAR"])
                        for seat in venue.seats])
            ids.append(str(show.id))
        db.commit()
    return ids


def show_seat_ids(show_id: str) -> list[str]:
    """Seat ids of a show in row/column order (so neighbours are adjacent)."""
    with SessionLocal() as db:
        rows = db.execute(
            select(ShowSeat.id).join(Seat, Seat.id == ShowSeat.seat_id)
            .where(ShowSeat.show_id == show_id).order_by(Seat.row_label, Seat.seat_number)
        ).all()
    return [str(r[0]) for r in rows]


def wait_port(port: int, timeout: float = 30) -> None:
    t = time.time()
    while time.time() - t < timeout:
        with socket.socket() as sk:
            if sk.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise RuntimeError(f"port {port} did not open")


class Server:
    """Backend under test (+ optional SMTP sink) as child processes."""

    def __init__(self, email: str, outbox: str, log_dir: Path | None = None):
        self.email, self.outbox, self.procs, self.log_dir = email, outbox, [], log_dir

    def __enter__(self):
        env = {**os.environ, "DATABASE_URL": DB_URL, "JWT_SECRET": JWT_SECRET, "PAYMENT_GATEWAY": "mock",
               "RUN_BACKGROUND_JOBS": "false", "EMAIL_OUTBOX_DIR": self.outbox, "PYTHONUNBUFFERED": "1"}
        if self.email == "file":
            env["EMAIL_BACKEND"] = "console"
        else:
            delay = "500" if self.email == "smtp500" else "0"
            self.procs.append(subprocess.Popen(
                [sys.executable, "-m", "bench.smtp_sink", "--port", str(SMTP_PORT), "--delay-ms", delay],
                cwd=BACKEND_DIR, stdout=subprocess.DEVNULL))
            wait_port(SMTP_PORT)
            env.update(EMAIL_BACKEND="smtp", SMTP_HOST="127.0.0.1", SMTP_PORT=str(SMTP_PORT),
                       SMTP_STARTTLS="false", SMTP_USERNAME="")
        log = open(Path(self.log_dir or tempfile.gettempdir()) / "server.log", "a")
        log.write(f"\n===== server start, email={self.email} =====\n")
        log.flush()
        self.procs.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT), "--log-level", "warning",
             "--no-access-log"], cwd=BACKEND_DIR, env=env, stdout=log, stderr=log))
        wait_port(PORT)
        return self

    def __exit__(self, *exc):
        self.stop()

    def stop(self):
        for p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
        time.sleep(0.5)


def buyer(i: int) -> dict:
    return {"full_name": f"Pembeli Uji {i}", "email": f"pembeli{i}@example.com", "phone_wa": "081200000000"}


GW = MockGateway(get_settings())


def webhook_payload(order_code: str, amount: str) -> dict:
    from decimal import Decimal
    return GW.build_notification(f"{order_code}-1", "success", Decimal(amount))


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def summary(values: list[float]) -> dict:
    return {"n": len(values), "mean": statistics.fmean(values) if values else None,
            "p50": pct(values, .5), "p95": pct(values, .95), "p99": pct(values, .99),
            "max": max(values) if values else None, "min": min(values) if values else None}


# --------------------------------------------------------------- scenario 1: metric 1

async def run_processing(email: str, concurrency: int, n_orders: int, seed: int) -> dict:
    """n_orders buyers, `concurrency` at a time: create order, then the gateway webhook."""
    show_id = reset_db(1)[0]
    seats = show_seat_ids(show_id)
    rng = random.Random(seed)
    plan, pos = [], 0
    for i in range(n_orders):  # 1-4 seats per order, typical small-theater group
        k = rng.randint(1, 4)
        plan.append((i, seats[pos:pos + k]))
        pos += k
    assert pos <= len(seats)

    outbox = tempfile.mkdtemp(prefix="bench-outbox-")
    client_rows, errors = [], []
    with Server(email, outbox, log_dir=LOG_DIR) as srv:
        queue: asyncio.Queue = asyncio.Queue()
        for p in plan:
            queue.put_nowait(p)
        limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
        async with httpx.AsyncClient(base_url=BASE, timeout=120, limits=limits) as c:
            async def user():
                while True:
                    try:
                        i, ids = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    t_a = time.perf_counter()
                    try:
                        r = await c.post("/api/orders", json={"show_id": show_id, "show_seat_ids": ids,
                                                              "buyer": buyer(i)})
                    except httpx.HTTPError as e:
                        errors.append(("order", type(e).__name__, ""))
                        continue
                    t_b = time.perf_counter()
                    if r.status_code != 201:
                        errors.append(("order", r.status_code, r.text[:200]))
                        continue
                    o = r.json()
                    try:
                        w = await c.post("/api/payments/notification",
                                         json=webhook_payload(o["order_code"], o["total_amount"]))
                    except httpx.HTTPError as e:
                        errors.append(("webhook", type(e).__name__, ""))
                        continue
                    t_c = time.perf_counter()
                    if w.status_code != 200:
                        errors.append(("webhook", w.status_code, w.text[:200]))
                    client_rows.append({"order_code": o["order_code"], "seats": len(ids),
                                        "order_ms": (t_b - t_a) * 1000, "webhook_ms": (t_c - t_b) * 1000,
                                        "order_server_ms": float(r.headers.get("x-process-time-ms", "nan")),
                                        "webhook_server_ms": float(w.headers.get("x-process-time-ms", "nan"))})

            t0 = time.perf_counter()
            timed_out = False
            users = asyncio.gather(*(user() for _ in range(concurrency)))
            done, _ = await asyncio.wait([users], timeout=SCENARIO_TIMEOUT)
            if not done:
                # A healthy run takes seconds. A frozen server is stopped so the
                # remaining requests fail fast and are counted as errors.
                timed_out = True
                completed_before_timeout = len(client_rows)
                errors.append(("scenario", "timeout",
                               f"{completed_before_timeout} orders finished within {SCENARIO_TIMEOUT} s"))
                while not queue.empty():
                    queue.get_nowait()
                srv.stop()
                await asyncio.wait([users], timeout=30)
            wall = time.perf_counter() - t0

        # wait for the background e-ticket tasks to finish
        expected = len(client_rows)
        deadline = time.time() + (5 if timed_out else 300)
        while time.time() < deadline:
            with SessionLocal() as db:
                done = db.scalar(select(func.count()).select_from(Notification)
                                 .where(Notification.status != NotificationStatus.QUEUED))
            if done >= expected:
                break
            await asyncio.sleep(0.2)
        drain = time.perf_counter() - t0

    # metric 1 straight from the database, same definition as app/services/metrics.py
    with SessionLocal() as db:
        rows = db.execute(text("""
            SELECT o.order_code, p.settled_at, n.sent_at, n.status,
                   (SELECT min(a.at) FROM audit_logs a WHERE a.order_id = o.id
                      AND a.action = 'TICKETS_ISSUED') AS issued_at,
                   (SELECT count(*) FROM order_items i WHERE i.order_id = o.id) AS seats
            FROM orders o JOIN payments p ON p.order_id = o.id AND p.status = 'SETTLED'
            LEFT JOIN notifications n ON n.order_id = o.id
        """)).all()
    shutil.rmtree(outbox, ignore_errors=True)
    by_code = {r["order_code"]: r for r in client_rows}
    orders = []
    for r in rows:
        if r.sent_at is None:
            errors.append(("email", r.order_code, str(r.status)))
            continue
        orders.append({**by_code.get(r.order_code, {}), "order_code": r.order_code, "seats": r.seats,
                       "processing_s": (r.sent_at - r.settled_at).total_seconds(),
                       "to_issued_s": (r.issued_at - r.settled_at).total_seconds() if r.issued_at else None,
                       "issued_to_sent_s": (r.sent_at - r.issued_at).total_seconds() if r.issued_at else None})
    proc = [o["processing_s"] for o in orders]
    return {
        "scenario": "processing", "email": email, "concurrency": concurrency, "n_orders": n_orders,
        "completed": len(orders), "timed_out": timed_out, "errors": errors[:20], "error_count": len(errors),
        "wall_s": wall, "drain_s": drain, "throughput_orders_per_s": len(orders) / drain if drain else None,
        "processing_s": summary(proc),
        "under_5s_pct": 100 * sum(x < 5 for x in proc) / len(proc) if proc else None,
        # Success = order accepted (201), webhook accepted (200) and e-ticket handed to the
        # mail server before the scenario timeout. Everything else (HTTP error, timeout,
        # e-mail failure) counts as a failed transaction, out of all n_orders attempted.
        "success_pct": 100 * len(orders) / n_orders if n_orders else None,
        "within_5s_of_attempted_pct": 100 * sum(x < 5 for x in proc) / n_orders if n_orders else None,
        "order_ms": summary([o["order_ms"] for o in orders if "order_ms" in o]),
        "webhook_ms": summary([o["webhook_ms"] for o in orders if "webhook_ms" in o]),
        "to_issued_s": summary([o["to_issued_s"] for o in orders if o["to_issued_s"] is not None]),
        "issued_to_sent_s": summary([o["issued_to_sent_s"] for o in orders if o["issued_to_sent_s"] is not None]),
        "orders": orders,
    }


# ----------------------------------------------------------- scenario 2: double booking

async def run_race(ks: list[int], trials: int) -> dict:
    show_id = reset_db(1)[0]
    seats = show_seat_ids(show_id)
    results, pos = [], 0
    outbox = tempfile.mkdtemp(prefix="bench-outbox-")
    with Server("file", outbox, log_dir=LOG_DIR):
        for k in ks:
            limits = httpx.Limits(max_connections=k, max_keepalive_connections=k)
            for t in range(trials):
                # fresh connections per trial, so no idle keep-alive connection is reused
                async with httpx.AsyncClient(base_url=BASE, timeout=120, limits=limits) as c:
                    seat = seats[pos]
                    pos += 1
                    start = asyncio.Event()

                    async def attempt(i):
                        await start.wait()
                        t_a = time.perf_counter()
                        try:
                            r = await c.post("/api/orders", json={"show_id": show_id, "show_seat_ids": [seat],
                                                                  "buyer": buyer(i)})
                            code = r.status_code
                        except httpx.HTTPError as e:
                            code = type(e).__name__
                        return code, (time.perf_counter() - t_a) * 1000

                    tasks = [asyncio.create_task(attempt(i)) for i in range(k)]
                    await asyncio.sleep(0.05)
                    start.set()  # release all buyers at the same instant
                    out = await asyncio.gather(*tasks)
                    codes = [o[0] for o in out]
                    with SessionLocal() as db:
                        live = db.scalar(text(
                            "SELECT count(*) FROM order_items i JOIN orders o ON o.id = i.order_id "
                            "WHERE i.show_seat_id = :s AND o.status IN ('PENDING_PAYMENT','PAID')"), {"s": seat})
                    results.append({"k": k, "trial": t, "won": codes.count(201), "rejected": codes.count(409),
                                    "other_codes": [str(x) for x in codes if x not in (201, 409)],
                                    "other": len(codes) - codes.count(201) - codes.count(409),
                                    "live_orders_for_seat": live,
                                    "p95_ms": pct([o[1] for o in out], .95), "max_ms": max(o[1] for o in out)})
    shutil.rmtree(outbox, ignore_errors=True)
    agg = []
    for k in ks:
        rs = [r for r in results if r["k"] == k]
        agg.append({"k": k, "trials": len(rs), "requests": k * len(rs),
                    "trials_exactly_one_winner": sum(r["won"] == 1 and r["live_orders_for_seat"] == 1 for r in rs),
                    "double_bookings": sum(max(0, r["live_orders_for_seat"] - 1) for r in rs),
                    "total_201": sum(r["won"] for r in rs), "total_409": sum(r["rejected"] for r in rs),
                    "total_other": sum(r["other"] for r in rs),
                    "p95_ms": pct([r["p95_ms"] for r in rs], .5), "max_ms": max(r["max_ms"] for r in rs)})
    return {"scenario": "race", "summary": agg, "trials": results}


# ------------------------------------------------------- scenario 3: overlapping pairs

async def run_overlap(buyers: int, trials: int, block: int = 6) -> dict:
    show_id = reset_db(1)[0]
    seats = show_seat_ids(show_id)
    rng = random.Random(7)
    results = []
    outbox = tempfile.mkdtemp(prefix="bench-outbox-")
    with Server("file", outbox, log_dir=LOG_DIR):
        limits = httpx.Limits(max_connections=buyers, max_keepalive_connections=buyers)
        for t in range(trials):
            async with httpx.AsyncClient(base_url=BASE, timeout=120, limits=limits) as c:
                blk = seats[t * block:(t + 1) * block]
                start = asyncio.Event()

                async def attempt(i):
                    j = rng.randrange(block - 1)
                    pair = [blk[j], blk[j + 1]]
                    rng.shuffle(pair)  # unsorted on purpose: the server must lock in a fixed order
                    await start.wait()
                    try:
                        r = await c.post("/api/orders", json={"show_id": show_id, "show_seat_ids": pair,
                                                              "buyer": buyer(i)})
                        return r.status_code
                    except httpx.HTTPError as e:
                        return type(e).__name__

                tasks = [asyncio.create_task(attempt(i)) for i in range(buyers)]
                await asyncio.sleep(0.05)
                start.set()
                codes = await asyncio.gather(*tasks)
                with SessionLocal() as db:
                    worst = db.scalar(text(
                        "SELECT coalesce(max(n), 0) FROM (SELECT count(*) n FROM order_items i "
                        "JOIN orders o ON o.id = i.order_id WHERE i.show_seat_id = ANY(:ids) "
                        "AND o.status IN ('PENDING_PAYMENT','PAID') GROUP BY i.show_seat_id) x"),
                        {"ids": blk})
                results.append({"trial": t, "won": codes.count(201), "rejected": codes.count(409),
                                "other_codes": [str(x) for x in codes if x not in (201, 409)],
                                "other": len(codes) - codes.count(201) - codes.count(409),
                                "max_orders_per_seat": worst})
    shutil.rmtree(outbox, ignore_errors=True)
    return {"scenario": "overlap", "buyers": buyers, "trials": trials, "block": block,
            "summary": {"requests": buyers * trials, "total_201": sum(r["won"] for r in results),
                        "total_409": sum(r["rejected"] for r in results),
                        "total_other": sum(r["other"] for r in results),
                        "seats_double_booked": sum(r["max_orders_per_seat"] > 1 for r in results),
                        "winners_per_trial": summary([r["won"] for r in results])},
            "per_trial": results}


# ----------------------------------------------------- scenario 4: duplicate webhooks

async def run_duplicate_webhooks(n_orders: int, copies: int) -> dict:
    show_id = reset_db(1)[0]
    seats = show_seat_ids(show_id)
    outbox = tempfile.mkdtemp(prefix="bench-outbox-")
    with Server("file", outbox, log_dir=LOG_DIR):
        async with httpx.AsyncClient(base_url=BASE, timeout=120) as c:
            orders = []
            for i in range(n_orders):
                r = await c.post("/api/orders", json={"show_id": show_id, "show_seat_ids": [seats[i]],
                                                      "buyer": buyer(i)})
                orders.append(r.json())
            codes = []
            for o in orders:
                payload = webhook_payload(o["order_code"], o["total_amount"])
                rs = await asyncio.gather(*(c.post("/api/payments/notification", json=payload)
                                            for _ in range(copies)))
                codes += [r.status_code for r in rs]
        await asyncio.sleep(3)
        with SessionLocal() as db:
            per_order = db.execute(text(
                "SELECT o.order_code, count(n.id) AS n FROM orders o "
                "LEFT JOIN notifications n ON n.order_id = o.id GROUP BY o.order_code")).all()
            tickets = db.scalar(text("SELECT count(*) FROM tickets"))
        emails = len(list(Path(outbox).glob("*.eml")))
    shutil.rmtree(outbox, ignore_errors=True)
    return {"scenario": "duplicate_webhooks", "orders": n_orders, "copies_per_order": copies,
            "webhook_requests": len(codes), "http_200": codes.count(200),
            "orders_with_exactly_one_email": sum(r.n == 1 for r in per_order),
            "orders_with_more_than_one_email": sum(r.n > 1 for r in per_order),
            "tickets_issued": tickets, "eml_files": emails}


# --------------------------------------------------------------------------- main

def environment() -> dict:
    cpu = ""
    try:
        cpu = next(line.split(":", 1)[1].strip() for line in open("/proc/cpuinfo") if "model name" in line)
    except Exception:
        pass
    mem = ""
    try:
        mem = f"{int(open('/proc/meminfo').readline().split()[1]) / 1024 / 1024:.1f} GiB"
    except Exception:
        pass
    with SessionLocal() as db:
        pg = db.scalar(text("SHOW server_version"))
    return {"timestamp": datetime.now(timezone.utc).isoformat(), "cpu": cpu, "cores": os.cpu_count(),
            "memory": mem, "os": platform.platform(), "python": platform.python_version(),
            "postgres": pg, "uvicorn_workers": 1, "db_pool": "pool_size=10, max_overflow=20",
            "note": "backend, database, SMTP sink and load generator on the same machine"}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--emails", default="file,smtp,smtp500")
    ap.add_argument("--levels", default="1,5,10,25,50")
    ap.add_argument("--processing-only", action="store_true")
    ap.add_argument("--correctness-only", action="store_true", help="skip scenario 1, keep its results")
    ap.add_argument("--repeats", type=int, default=1,
                    help="independent repetitions per (email, level), each from a fresh DB and server")
    ap.add_argument("--orders", type=int, default=200, help="orders per level (level 1 uses at most 100)")
    a = ap.parse_args()
    levels, n, emails = [int(x) for x in a.levels.split(",")], a.orders, a.emails.split(",")
    ks, trials = [2, 10, 50, 100, 200], 20
    if a.quick:
        levels, n, emails, ks, trials = [1, 10], 30, ["file"], [2, 20], 3
    out = Path(a.out or BENCH_DIR / "results" / datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True, exist_ok=True)
    global LOG_DIR
    LOG_DIR = out
    if not (a.correctness_only and (out / "environment.json").exists()):
        (out / "environment.json").write_text(json.dumps(environment(), indent=2))

    proc = []
    for email in ([] if a.correctness_only else emails):
        for c in levels:
            for rep in range(a.repeats):
                n_orders = min(n, 100) if c == 1 else n
                print(f"[processing] email={email} concurrency={c} orders={n_orders} rep={rep + 1}/{a.repeats}",
                      flush=True)
                # rep 0 keeps the original seed so a single run reproduces the 8 Dec results
                r = await run_processing(email, c, n_orders, seed=c + 1000 * rep)
                r["rep"] = rep + 1
                p = r["processing_s"]
                print(f"   done {r['completed']}/{n_orders} errors={r['error_count']} timed_out={r['timed_out']} "
                      f"P50={p['p50']} P95={p['p95']} max={p['max']}", flush=True)
                proc.append(r)
                (out / "processing.json").write_text(json.dumps(proc, indent=1, default=str))

    if a.processing_only:
        print(f"results in {out}")
        return

    print("[race] same seat", flush=True)
    race = await run_race(ks, trials)
    (out / "race.json").write_text(json.dumps(race, indent=1, default=str))
    for row in race["summary"]:
        print("  ", row, flush=True)

    print("[overlap] adjacent pairs", flush=True)
    ov = await run_overlap(buyers=50 if not a.quick else 10, trials=trials)
    (out / "overlap.json").write_text(json.dumps(ov, indent=1, default=str))
    print("  ", ov["summary"], flush=True)

    print("[duplicate webhooks]", flush=True)
    dup = await run_duplicate_webhooks(n_orders=50 if not a.quick else 5, copies=5)
    (out / "duplicate_webhooks.json").write_text(json.dumps(dup, indent=1, default=str))
    print("  ", dup, flush=True)
    print(f"results in {out}")


if __name__ == "__main__":
    asyncio.run(main())
