"""Buyer-facing API (no login)."""

import io
import uuid

import qrcode
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..models import Order, OrderStatus, Payment, PaymentStatus, Show, ShowStatus
from ..payments import get_gateway
from ..ratelimit import limit_order_create, limit_order_read
from ..schemas import OrderCreate, OrderCreated, OrderOut, QrisOut, ShowDetail, ShowSummary
from ..services import booking
from ..services.site import site_content
from ..services.tickets import deliver_order
from .common import load_seats, order_seats, public_layout, seat_out, show_summary, ticket_status

router = APIRouter(prefix="/api", tags=["public"])


@router.get("/config")
def public_config(s: Settings = Depends(get_settings), db: Session = Depends(get_db)):
    """Settings the frontend needs (so business rules live only in the backend).
    Logo, tagline and hero picture can be changed by the admin in the CMS."""
    site = site_content(db, s)
    return {
        "theater_name": s.theater_name,
        "theater_tagline": site["theater_tagline"],
        "theater_logo_url": site["theater_logo_url"],
        "hero_image_url": site["hero_image_url"],
        "contact_whatsapp": s.contact_whatsapp,
        "contact_instagram": s.contact_instagram,
        "contact_email": s.contact_email,
        "hold_minutes": s.hold_minutes,
        "max_seats_per_order": s.max_seats_per_order,
        "currency": s.currency,
        "buyer_phone_required": s.buyer_phone_required,
        "form_extra_fields": [f.model_dump() for f in s.form_extra_fields],
        "payment_gateway": s.payment_gateway,
        # True = Midtrans sandbox: the order page shows the simulator helper (no real money).
        "payment_sandbox": s.payment_gateway == "midtrans" and not s.midtrans_is_production,
    }


@router.get("/shows", response_model=list[ShowSummary])
def list_shows(db: Session = Depends(get_db)):
    shows = db.scalars(select(Show).where(Show.status == ShowStatus.ON_SALE,
                                          Show.starts_at > booking.now()).order_by(Show.starts_at)).all()
    return [show_summary(sh, load_seats(db, sh.id)) for sh in shows]


@router.get("/shows/{show_id}", response_model=ShowDetail)
def get_show(show_id: uuid.UUID, db: Session = Depends(get_db)):
    show = db.get(Show, show_id)
    if show is None or show.status == ShowStatus.DRAFT:
        raise HTTPException(404, "Pertunjukan tidak ditemukan")
    seats = load_seats(db, show.id)
    return ShowDetail(**show_summary(show, seats).model_dump(), seats=[seat_out(s) for s in seats],
                      layout=public_layout(show))


@router.post("/orders", response_model=OrderCreated, status_code=201,
             dependencies=[Depends(limit_order_create)])
def create_order(body: OrderCreate, db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    order = booking.hold_seats(
        db, s, body.show_id, body.show_seat_ids,
        booking.BuyerInput(body.buyer.full_name, str(body.buyer.email), body.buyer.phone_wa, body.extra_fields),
    )
    try:
        booking.start_payment(db, s, get_gateway(), order)
    except booking.BookingError:
        # Hold stays; the buyer can retry payment from the order page until it expires.
        pass
    db.refresh(order)
    return OrderCreated(order_code=order.order_code, payment_url=order.payment_url,
                        hold_expires_at=order.hold_expires_at, total_amount=order.total_amount)


def _get_order(db: Session, code: str) -> Order:
    order = db.scalars(select(Order).where(Order.order_code == code.upper())).one_or_none()
    if order is None:
        raise HTTPException(404, "Pesanan tidak ditemukan")
    return order


def _order_out(db: Session, o: Order) -> OrderOut:
    qr = booking.qr_of(o)
    return OrderOut(
        order_code=o.order_code, status=o.status, total_amount=o.total_amount,
        hold_expires_at=o.hold_expires_at, created_at=o.created_at, paid_at=o.paid_at,
        # after a failed attempt the old link is a dead end; the page then offers a retry
        payment_url=None if o.status == OrderStatus.PENDING_PAYMENT and not any(
            p.status == PaymentStatus.PENDING for p in o.payments) else o.payment_url,
        seats=order_seats(o), ticket_status=ticket_status(o),
        show=show_summary(o.show, load_seats(db, o.show_id)), buyer_name=o.buyer.full_name,
        qris=QrisOut(image_path=f"/api/orders/{o.order_code}/qris.png",
                     gateway_image_url=qr.get("image_url")) if qr else None,
    )


@router.get("/orders/{code}", response_model=OrderOut, dependencies=[Depends(limit_order_read)])
def get_order(code: str, db: Session = Depends(get_db)):
    return _order_out(db, _get_order(db, code))


@router.post("/orders/{code}/check-payment", response_model=OrderOut,
             dependencies=[Depends(limit_order_read)])
def check_payment(code: str, bg: BackgroundTasks, db: Session = Depends(get_db),
                  s: Settings = Depends(get_settings)):
    """The order page calls this every few seconds while unpaid. It asks the gateway
    directly, so payment is detected even when the webhook cannot reach us (localhost)."""
    o = _get_order(db, code)
    if o.status == OrderStatus.PENDING_PAYMENT:
        refs = [p.gateway_ref for p in o.payments if p.status == PaymentStatus.PENDING and p.gateway_ref]
        for ref in refs:
            paid = booking.check_payment(db, s, get_gateway(), ref)
            if paid is not None:
                bg.add_task(deliver_order, paid.id, s)
                break
        db.expire_all()
        o = _get_order(db, code)
    return _order_out(db, o)


@router.get("/orders/{code}/qris.png", dependencies=[Depends(limit_order_read)])
def qris_image(code: str, db: Session = Depends(get_db)):
    qr = booking.qr_of(_get_order(db, code))
    if not qr:
        raise HTTPException(404, "Tidak ada QRIS aktif untuk pesanan ini")
    if not qr.get("string"):
        return RedirectResponse(qr["image_url"])
    buf = io.BytesIO()
    qrcode.make(qr["string"], box_size=10, border=2).save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/orders/{code}/pay", response_model=OrderCreated, dependencies=[Depends(limit_order_read)])
def retry_payment(code: str, db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    o = _get_order(db, code)
    booking.start_payment(db, s, get_gateway(), o)
    db.refresh(o)
    return OrderCreated(order_code=o.order_code, payment_url=o.payment_url,
                        hold_expires_at=o.hold_expires_at, total_amount=o.total_amount)
