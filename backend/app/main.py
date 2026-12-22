import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .auth import hash_password, verify_password
from .config import Settings, get_settings, is_production, production_problems
from .db import Base, SessionLocal, engine
from .models import AdminRole, AdminUser, UploadedFile
from .routers import admin, cms, live, payments, public
from .payments import get_gateway
from .seed import fill_demo_data
from .services import layout
from .services.booking import BookingError, check_payment, expire_holds, pending_payment_refs
from .services.tickets import deliver_order

logger = logging.getLogger("tiket")


def init_db() -> None:
    """Create tables, upgrade an older database in place (new columns, see
    services/layout.py) and create the first admin."""
    s = get_settings()
    # One server copy at a time: a host may start several at once on an empty database.
    # The lock is released when this small transaction ends.
    with engine.begin() as lock:
        lock.execute(text("SELECT pg_advisory_xact_lock(727401)"))
        _init_db(s)


def _init_db(s: Settings) -> None:
    Base.metadata.create_all(engine)
    layout.migrate(engine)
    with SessionLocal() as db:
        layout.backfill(db)
        if db.scalar(select(AdminUser).limit(1)) is None:
            db.add(AdminUser(full_name="Admin", email=s.bootstrap_admin_email.lower(),
                             password_hash=hash_password(s.bootstrap_admin_password), role=AdminRole.OWNER))
            db.commit()
        elif is_production(s):
            _replace_weak_first_admin(db, s)
        if s.seed_demo_data:
            fill_demo_data(db, s)


WELL_KNOWN = ("admin123", "admin", "password")


def _replace_weak_first_admin(db: Session, s: Settings) -> None:
    """A first start with a weak BOOTSTRAP_ADMIN_PASSWORD may have left an admin account that
    keeps the server from starting. Nobody could log in to it here, so once the setting is
    fixed that single account simply takes the new email and password."""
    admins = db.scalars(select(AdminUser)).all()
    if len(admins) == 1 and any(verify_password(p, admins[0].password_hash) for p in WELL_KNOWN):
        admins[0].email = s.bootstrap_admin_email.lower()
        admins[0].password_hash = hash_password(s.bootstrap_admin_password)
        db.commit()
        logger.info("first admin account updated from BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD")


def refuse_unsafe_settings() -> None:
    """Runs before the database is touched, so a weak password never becomes an account."""
    s = get_settings()
    problems = production_problems(s)
    if problems and is_production(s):
        raise RuntimeError(REFUSED + "\n- ".join(problems))


REFUSED = "Refusing to start in production (see docs/security.md):\n- "


def weak_admin_accounts() -> list[str]:
    """Admin accounts whose password is still a well-known one (e.g. the old default
    admin123, which is written in the public repo)."""
    with SessionLocal() as db:
        return [a.email for a in db.scalars(select(AdminUser))
                if any(verify_password(p, a.password_hash) for p in WELL_KNOWN)]


def check_security() -> None:
    """Refuse to start a public (production) server with known secrets or the mock
    gateway. On a laptop only warn, so local development stays easy."""
    s = get_settings()
    problems = production_problems(s)
    weak = weak_admin_accounts()
    if weak:
        problems.append(f"admin account(s) {', '.join(weak)} still use a well-known password; change it with "
                        "`python -m app.set_password <email>`")
    if not problems:
        return
    if is_production(s):
        raise RuntimeError(REFUSED + "\n- ".join(problems))
    for p in problems:
        logger.warning("SECURITY (ok on a laptop, must be fixed before deploying): %s", p)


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
    refuse_unsafe_settings()
    init_db()
    check_security()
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


_prod = is_production(get_settings())
# The API explorer (/docs) is handy on a laptop; on the public server it stays off.
app = FastAPI(title="Sistem Tiket Teater", version="0.1.0", lifespan=lifespan,
              docs_url=None if _prod else "/docs", redoc_url=None if _prod else "/redoc",
              openapi_url=None if _prod else "/openapi.json")
# Admin login uses a Bearer token, not cookies, so the browser never needs to send
# credentials cross-site (allow_credentials=False).
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"], expose_headers=["X-Process-Time-Ms"])


@app.middleware("http")
async def timing(request: Request, call_next):
    """Server-side latency per request, exposed as a header and logged."""
    t0 = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - t0) * 1000
    response.headers["X-Process-Time-Ms"] = f"{ms:.1f}"
    # Basic hardening headers: no MIME sniffing of uploads, no framing of API answers.
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    logger.info("%s %s %d %.1fms", request.method, request.url.path, response.status_code, ms)
    return response


@app.exception_handler(BookingError)
async def booking_error(_: Request, exc: BookingError):
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc), **exc.detail})


@app.get("/health")
@app.get("/api/health")
def health():
    return {"ok": True}


# Uploaded pictures (posters, hero, logo), from the disk or from the database.
if get_settings().storage_backend == "local":
    from pathlib import Path

    Path(get_settings().upload_dir).mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=get_settings().upload_dir), name="uploads")
elif get_settings().storage_backend == "database":

    @app.get("/uploads/{name}")
    def uploaded_file(name: str):
        with SessionLocal() as db:
            f = db.get(UploadedFile, name)
        if f is None:
            raise HTTPException(404, "Gambar tidak ditemukan")
        # A name never gets other content, so browsers and the host's CDN may keep it.
        return Response(f.data, media_type=f.content_type,
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})

app.include_router(public.router)
app.include_router(live.router)
app.include_router(payments.router)
app.include_router(admin.auth_router)
app.include_router(admin.router)
app.include_router(cms.router)
