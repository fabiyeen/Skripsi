"""Payment gateway webhook (automatic payment verification)."""

from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..models import Payment
from ..payments import get_gateway
from ..payments.base import InvalidNotification
from ..services import booking
from ..services.tickets import deliver_order

router = APIRouter(prefix="/api/payments", tags=["payments"])


def handle_notification(payload: dict, db: Session, s: Settings, bg: BackgroundTasks) -> dict:
    try:
        notif = get_gateway().parse_notification(payload)
    except InvalidNotification as e:
        raise HTTPException(400, f"Notifikasi tidak valid: {e}") from e
    order = booking.apply_notification(db, s, notif)
    if order is not None:
        bg.add_task(deliver_order, order.id, s)
    return {"ok": True}


@router.post("/notification")
def notification(bg: BackgroundTasks, payload: dict = Body(...), db: Session = Depends(get_db),
                 s: Settings = Depends(get_settings)):
    """Set this URL as the notification URL in the gateway dashboard:
    https://<backend>/api/payments/notification

    Deliberately a plain `def`: FastAPI runs it in the thread pool. As `async def`
    the blocking database calls ran on the event loop, and with ~50 payments at
    once the server froze (found by bench/run_bench.py, see bench/README.md)."""
    return handle_notification(payload, db, s, bg)


@router.get("/mock/{gateway_ref}")
def mock_payment_info(gateway_ref: str, db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    if s.payment_gateway != "mock":
        raise HTTPException(404)
    p = db.scalars(select(Payment).where(Payment.gateway_ref == gateway_ref)).one_or_none()
    if p is None:
        raise HTTPException(404, "Pembayaran tidak ditemukan")
    return {"gateway_ref": p.gateway_ref, "amount": p.amount, "status": p.status, "order_code": p.order.order_code}


@router.post("/mock/{gateway_ref}/{result}")
def mock_complete(gateway_ref: str, result: str, bg: BackgroundTasks, db: Session = Depends(get_db),
                  s: Settings = Depends(get_settings)):
    """Demo only: simulates the gateway calling the webhook. result = success|failure|expire."""
    if s.payment_gateway != "mock":
        raise HTTPException(404)
    p = db.scalars(select(Payment).where(Payment.gateway_ref == gateway_ref)).one_or_none()
    if p is None:
        raise HTTPException(404, "Pembayaran tidak ditemukan")
    amount: Decimal = p.amount
    db.rollback()
    payload = get_gateway().build_notification(gateway_ref, result, amount)  # type: ignore[attr-defined]
    return handle_notification(payload, db, s, bg)
