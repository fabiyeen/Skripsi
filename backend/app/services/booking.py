"""Seat hold, payment confirmation and hold expiry.

This is the core of the thesis solution (Bab III flowchart 03 and sequence 04):
- hold_seats(): one atomic transaction, rows locked with SELECT ... FOR UPDATE,
  so two buyers can never hold the same seat.
- apply_notification(): webhook from the gateway; idempotent; HELD -> BOOKED.
- check_payment() / poll_pending_payments(): ask the gateway for the status when its
  webhook cannot reach us (localhost); feeds the same apply_notification().
- expire_holds(): background sweep; HELD -> AVAILABLE when the hold runs out.
"""

import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import (
    Buyer,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentStatus,
    SeatStatus,
    Show,
    ShowSeat,
    ShowStatus,
)
from ..payments.base import GatewayNotification, PaymentGateway, PaymentRequest
from .audit import log

logger = logging.getLogger("tiket")

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class BookingError(Exception):
    def __init__(self, message: str, status_code: int = 400, detail: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail or {}


@dataclass
class BuyerInput:
    full_name: str
    email: str
    phone_wa: str | None
    extra_fields: dict


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_order_code() -> str:
    return "TT" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


def _validate_show(show: Show | None, t: datetime) -> Show:
    if show is None:
        raise BookingError("Pertunjukan tidak ditemukan", 404)
    if show.status != ShowStatus.ON_SALE:
        raise BookingError("Penjualan tiket untuk pertunjukan ini belum/tidak dibuka", 409)
    if t >= show.starts_at:
        raise BookingError("Pertunjukan ini sudah dimulai, jadi tiketnya tidak dijual lagi", 409)
    if show.sales_open_at and t < show.sales_open_at:
        raise BookingError("Penjualan belum dibuka", 409)
    if show.sales_close_at and t > show.sales_close_at:
        raise BookingError("Penjualan sudah ditutup", 409)
    return show


def _validate_buyer(buyer: BuyerInput, settings: Settings) -> None:
    if settings.buyer_phone_required and not (buyer.phone_wa or "").strip():
        raise BookingError("Nomor WhatsApp wajib diisi", 422)
    for f in settings.form_extra_fields:
        if f.required and not str(buyer.extra_fields.get(f.key, "")).strip():
            raise BookingError(f"'{f.label}' wajib diisi", 422)
    allowed = {f.key for f in settings.form_extra_fields}
    unknown = set(buyer.extra_fields) - allowed
    if unknown:
        raise BookingError(f"Kolom tidak dikenal: {', '.join(sorted(unknown))}", 422)


def _check_active_orders(db: Session, settings: Settings, email: str, t: datetime) -> None:
    """One buyer (email) may only have a few unpaid holds at once, so nobody can block
    many seats by ordering again and again without paying."""
    limit = settings.max_active_orders_per_email
    if limit <= 0:
        return
    active = db.scalar(
        select(func.count()).select_from(Order).join(Buyer, Buyer.id == Order.buyer_id)
        .where(Buyer.email == email.strip().lower(), Order.status == OrderStatus.PENDING_PAYMENT,
               Order.hold_expires_at > t))
    if active and active >= limit:
        raise BookingError(f"Masih ada {active} pesanan yang belum dibayar dengan email ini. "
                           "Selesaikan pembayaran atau tunggu sampai waktunya habis.", 429)


def hold_seats(db: Session, settings: Settings, show_id: uuid.UUID, show_seat_ids: list[uuid.UUID],
               buyer: BuyerInput) -> Order:
    """Atomically hold seats and create a PENDING_PAYMENT order. Raises BookingError(409)
    if any seat is already taken. Commits on success, rolls back on failure."""
    ids = sorted(set(show_seat_ids))
    if not ids:
        raise BookingError("Pilih minimal satu kursi", 422)
    if len(ids) > settings.max_seats_per_order:
        raise BookingError(f"Maksimal {settings.max_seats_per_order} kursi per pesanan", 422)
    _validate_buyer(buyer, settings)

    t = now()
    try:
        _validate_show(db.get(Show, show_id), t)
        _check_active_orders(db, settings, buyer.email, t)
        # Lock in a fixed order (by id) so concurrent requests cannot deadlock.
        seats = db.scalars(
            select(ShowSeat).where(ShowSeat.id.in_(ids), ShowSeat.show_id == show_id)
            .order_by(ShowSeat.id).with_for_update()
        ).all()
        if len(seats) != len(ids):
            raise BookingError("Kursi tidak ditemukan pada pertunjukan ini", 404)

        taken = []
        for s in seats:
            if s.status == SeatStatus.HELD and s.hold_expires_at and s.hold_expires_at <= t:
                _release_expired_hold(db, s)  # lazy expiry: the sweeper may not have run yet
            if s.status != SeatStatus.AVAILABLE:
                taken.append(s.seat.label)
        if taken:
            raise BookingError("Kursi sudah diambil pembeli lain", 409, {"taken": taken})

        expires = t + timedelta(minutes=settings.hold_minutes)
        b = Buyer(full_name=buyer.full_name.strip(), email=buyer.email.strip().lower(),
                  phone_wa=(buyer.phone_wa or "").strip() or None)
        db.add(b)
        order = Order(order_code=new_order_code(), buyer=b, show_id=show_id,
                      status=OrderStatus.PENDING_PAYMENT, total_amount=sum(s.price for s in seats), seat_count=len(seats),
                      extra_fields=buyer.extra_fields, hold_expires_at=expires, created_at=t)
        db.add(order)
        db.flush()
        for s in seats:
            s.status, s.order_id, s.hold_expires_at = SeatStatus.HELD, order.id, expires
            db.add(OrderItem(order_id=order.id, show_seat_id=s.id, price=s.price))
        log(db, "buyer", "ORDER_HELD", order_id=order.id, seats=",".join(s.seat.label for s in seats))
        db.commit()
        return order
    except Exception:
        db.rollback()
        raise


def _release_expired_hold(db: Session, seat: ShowSeat) -> None:
    old_order_id = seat.order_id
    seat.status, seat.order_id, seat.hold_expires_at = SeatStatus.AVAILABLE, None, None
    if old_order_id:
        db.execute(update(Order).where(Order.id == old_order_id, Order.status == OrderStatus.PENDING_PAYMENT)
                   .values(status=OrderStatus.EXPIRED))


def start_payment(db: Session, settings: Settings, gateway: PaymentGateway, order: Order) -> Payment:
    """Create a payment attempt at the gateway. Allowed while the hold is valid
    (first try, or a retry after a failed payment)."""
    order = db.scalars(select(Order).where(Order.id == order.id).with_for_update()).one()
    if order.status != OrderStatus.PENDING_PAYMENT or order.hold_expires_at <= now():
        db.rollback()
        raise BookingError("Pesanan sudah tidak bisa dibayar (kedaluwarsa atau selesai)", 409)
    attempt = len(order.payments) + 1
    remaining = max(1, int((order.hold_expires_at - now()).total_seconds() // 60))
    req = PaymentRequest(
        gateway_ref=f"{order.order_code}-{attempt}", order_code=order.order_code,
        amount=order.total_amount, buyer_name=order.buyer.full_name, buyer_email=order.buyer.email,
        buyer_phone=order.buyer.phone_wa,
        items=[(i.show_seat.seat.label, i.price) for i in order.items], expiry_minutes=remaining,
    )
    try:
        created = gateway.create_payment(req)
    except Exception as e:
        db.rollback()
        raise BookingError(f"Gagal menghubungi payment gateway: {e}", 502) from e
    raw = dict(created.raw)
    if created.qr_image_url or created.qr_string:
        # Kept under our own keys so later status updates cannot lose the QR.
        raw["_qr"] = {"image_url": created.qr_image_url, "string": created.qr_string}
    payment = Payment(order_id=order.id, gateway=gateway.name, gateway_ref=created.gateway_ref,
                      amount=order.total_amount, status=PaymentStatus.PENDING, raw_payload=raw)
    db.add(payment)
    order.payment_url = created.payment_url
    log(db, "system", "PAYMENT_CREATED", order_id=order.id, gateway_ref=created.gateway_ref, attempt=attempt)
    db.commit()
    return payment


def apply_notification(db: Session, settings: Settings, notif: GatewayNotification,
                       source: str = "webhook") -> Order | None:
    """Apply a verified gateway notification. Idempotent. Returns the order if it just
    became PAID (so the caller issues tickets), else None. `source` (webhook | poll) is
    kept in the audit log so the sandbox timing report can tell the two paths apart."""
    t = now()
    payment = db.scalars(select(Payment).where(Payment.gateway_ref == notif.gateway_ref)
                         .with_for_update()).one_or_none()
    if payment is None:
        db.rollback()
        raise BookingError("Pembayaran tidak dikenal", 404)
    if payment.status in (PaymentStatus.SETTLED, PaymentStatus.FAILED, PaymentStatus.EXPIRED) \
            and payment.status == notif.status:
        db.rollback()
        return None  # duplicate webhook
    if payment.status == PaymentStatus.SETTLED:
        db.rollback()
        return None  # never downgrade a settled payment
    if payment.status == PaymentStatus.PENDING and notif.status == PaymentStatus.PENDING:
        db.rollback()
        return None  # nothing new (e.g. a status poll before the buyer paid)
    if notif.amount != payment.amount:
        log(db, "gateway", "PAYMENT_AMOUNT_MISMATCH", order_id=payment.order_id,
            expected=payment.amount, got=notif.amount)
        db.commit()
        raise BookingError("Nominal pembayaran tidak sesuai", 400)

    order = db.scalars(select(Order).where(Order.id == payment.order_id).with_for_update()).one()
    qr = (payment.raw_payload or {}).get("_qr")
    payment.status, payment.method = notif.status, notif.method
    payment.raw_payload = notif.raw | ({"_qr": qr} if qr else {})

    if notif.status != PaymentStatus.SETTLED:
        log(db, "gateway", f"PAYMENT_{notif.status}", order_id=order.id, gateway_ref=notif.gateway_ref)
        db.commit()
        return None

    payment.settled_at = t
    if order.status == OrderStatus.PAID:
        log(db, "gateway", "PAYMENT_DUPLICATE_SETTLED", order_id=order.id, gateway_ref=notif.gateway_ref)
        order.status = OrderStatus.PAID  # keep; admin refunds the extra payment manually
        db.commit()
        return None

    item_seat_ids = [i.show_seat_id for i in order.items]
    seats = db.scalars(select(ShowSeat).where(ShowSeat.id.in_(item_seat_ids))
                       .order_by(ShowSeat.id).with_for_update()).all()

    def usable(s: ShowSeat) -> bool:
        if s.status == SeatStatus.HELD and s.order_id == order.id:
            return True
        return settings.rebook_late_payments and s.status == SeatStatus.AVAILABLE

    # An order the admin cancelled stays cancelled, even if its seats are still free:
    # the buyer paid on a page that was still open, so the money has to go back.
    cancelled = order.status == OrderStatus.CANCELLED
    if not cancelled and all(usable(s) for s in seats):
        for s in seats:
            s.status, s.order_id, s.hold_expires_at = SeatStatus.BOOKED, order.id, None
        late = order.status != OrderStatus.PENDING_PAYMENT or order.hold_expires_at <= t
        order.status, order.paid_at = OrderStatus.PAID, t
        log(db, "gateway", "ORDER_PAID", order_id=order.id, late_payment=late, source=source)
        db.commit()
        return order

    order.status = OrderStatus.REFUND_REQUIRED
    log(db, "gateway", "ORDER_REFUND_REQUIRED", order_id=order.id,
        reason="paid after the admin cancelled the order" if cancelled else "seats resold after hold expired")
    db.commit()
    return None


def qr_of(order: Order) -> dict | None:
    """QR data of the order's newest pending payment, if the gateway gave one (QRIS)."""
    pending = [p for p in order.payments if p.status == PaymentStatus.PENDING]
    if order.status != OrderStatus.PENDING_PAYMENT or not pending:
        return None
    latest = max(pending, key=lambda p: p.created_at)
    return (latest.raw_payload or {}).get("_qr")


def check_payment(db: Session, settings: Settings, gateway: PaymentGateway, gateway_ref: str) -> Order | None:
    """Ask the gateway whether this payment is done and apply the answer exactly like a
    webhook would. Returns the order if it just became PAID. Gateway errors are
    swallowed (the next poll tries again)."""
    db.rollback()  # do not hold any lock while waiting on the network
    try:
        notif = gateway.get_status(gateway_ref)
    except Exception as e:  # network hiccup, bad key, bad signature: try again next poll
        logger.warning("payment status check %s failed: %s", gateway_ref, e)
        return None
    if notif is None:
        return None
    try:
        return apply_notification(db, settings, notif, source="poll")
    except BookingError:
        return None


def pending_payment_refs(db: Session, limit: int = 200) -> list[str]:
    """Payments still waiting, for orders still waiting. Polled by the background loop."""
    refs = db.scalars(
        select(Payment.gateway_ref).join(Order, Order.id == Payment.order_id)
        .where(Payment.status == PaymentStatus.PENDING, Order.status == OrderStatus.PENDING_PAYMENT)
        .order_by(Payment.created_at).limit(limit)
    ).all()
    db.rollback()
    return [r for r in refs if r]


def expire_holds(db: Session) -> int:
    """Expire PENDING_PAYMENT orders whose hold ended and free their seats."""
    t = now()
    orders = db.scalars(
        select(Order).where(Order.status == OrderStatus.PENDING_PAYMENT, Order.hold_expires_at <= t)
        .with_for_update(skip_locked=True).limit(200)
    ).all()
    for o in orders:
        o.status = OrderStatus.EXPIRED
        db.execute(update(ShowSeat).where(ShowSeat.order_id == o.id, ShowSeat.status == SeatStatus.HELD)
                   .values(status=SeatStatus.AVAILABLE, order_id=None, hold_expires_at=None))
        db.execute(update(Payment).where(Payment.order_id == o.id, Payment.status == PaymentStatus.PENDING)
                   .values(status=PaymentStatus.EXPIRED))
        log(db, "system", "ORDER_EXPIRED", order_id=o.id)
    db.commit()
    return len(orders)


def cancel_order(db: Session, order_id: uuid.UUID, actor: str, reason: str) -> Order:
    """Admin cancels an order (e.g. refund). Seats go back to AVAILABLE."""
    order = db.scalars(select(Order).where(Order.id == order_id).with_for_update()).one_or_none()
    if order is None:
        raise BookingError("Pesanan tidak ditemukan", 404)
    if order.status in (OrderStatus.CANCELLED, OrderStatus.EXPIRED):
        raise BookingError("Pesanan sudah tidak aktif", 409)
    db.execute(update(ShowSeat).where(ShowSeat.order_id == order.id)
               .values(status=SeatStatus.AVAILABLE, order_id=None, hold_expires_at=None))
    order.status = OrderStatus.CANCELLED
    log(db, actor, "ORDER_CANCELLED", order_id=order.id, reason=reason)
    db.commit()
    return order
