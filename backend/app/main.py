import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from sqlalchemy import select

from .auth import hash_password
from .config import get_settings
from .db import Base, SessionLocal, engine
from .models import AdminRole, AdminUser
from .routers import admin, cms, live, payments, public
from .payments import get_gateway
from .services.booking import BookingError, check_payment, expire_holds, pending_payment_refs
from .services.tickets import deliver_order

logger = logging.getLogger("tiket")


def init_db() -> None:
    """Create tables and the first admin. For schema changes later, add Alembic."""
    Base.metadata.create_all(engine)
    s = get_settings()
    with SessionLocal() as db:
        if db.scalar(select(AdminUser).limit(1)) is None:
            db.add(AdminUser(full_name="Admin", email=s.bootstrap_admin_email.lower(),
                             password_hash=hash_password(s.bootstrap_admin_password), role=AdminRole.OWNER))
            db.commit()


async def expiry_loop() -> None:
    s = get_settings()
    while True:
        try:
            with SessionLocal() as db:
                n = await asyncio.to_thread(expire_holds, db)
                if n:
                    logger.info("expired %d holds", n)
        except Exception:
            logger.exception("hold expiry sweep failed")
        await asyncio.sleep(s.expire_sweep_seconds)


def poll_payments_once() -> int:
    """Ask the gateway about every unpaid payment. Fallback for the webhook, which
    cannot reach a laptop. Returns how many orders became PAID."""
    s, gw, paid = get_settings(), get_gateway(), 0
    with SessionLocal() as db:
        for ref in pending_payment_refs(db):
            order = check_payment(db, s, gw, ref)
            if order is not None:
                paid += 1
                deliver_order(order.id, s)
    return paid


async def payment_poll_loop() -> None:
    s = get_settings()
    while True:
        await asyncio.sleep(s.payment_poll_seconds)
        try:
            n = await asyncio.to_thread(poll_payments_once)
            if n:
                logger.info("payment poll: %d order(s) paid", n)
        except Exception:
            logger.exception("payment poll failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    s = get_settings()
    tasks = []
    if s.run_background_jobs:
        tasks.append(asyncio.create_task(expiry_loop()))
        # The mock gateway calls the webhook itself, so there is nothing to poll.
        if s.payment_gateway != "mock" and s.payment_poll_seconds > 0:
            tasks.append(asyncio.create_task(payment_poll_loop()))
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="Sistem Tiket Teater", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Process-Time-Ms"])


@app.middleware("http")
async def timing(request: Request, call_next):
    """Server-side latency per request, exposed as a header and logged."""
    t0 = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - t0) * 1000
    response.headers["X-Process-Time-Ms"] = f"{ms:.1f}"
    logger.info("%s %s %d %.1fms", request.method, request.url.path, response.status_code, ms)
    return response


@app.exception_handler(BookingError)
async def booking_error(_: Request, exc: BookingError):
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc), **exc.detail})


@app.get("/health")
def health():
    return {"ok": True}


# Uploaded pictures (posters, hero, logo). Cloud storage would serve its own URLs.
if get_settings().storage_backend == "local":
    from pathlib import Path

    Path(get_settings().upload_dir).mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=get_settings().upload_dir), name="uploads")

app.include_router(public.router)
app.include_router(live.router)
app.include_router(payments.router)
app.include_router(admin.auth_router)
app.include_router(admin.router)
app.include_router(cms.router)
