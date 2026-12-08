import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from .auth import hash_password
from .config import get_settings
from .db import Base, SessionLocal, engine
from .models import AdminRole, AdminUser
from .routers import admin, payments, public
from .services.booking import BookingError, expire_holds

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


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(expiry_loop()) if get_settings().run_background_jobs else None
    yield
    if task:
        task.cancel()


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


app.include_router(public.router)
app.include_router(payments.router)
app.include_router(admin.auth_router)
app.include_router(admin.router)
