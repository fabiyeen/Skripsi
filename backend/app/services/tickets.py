"""E-ticket issuance and delivery. Runs after a payment is confirmed.

Metric 1 (order processing time) = notifications.sent_at - payments.settled_at.
"""

import hashlib
import hmac
import io
import logging
import secrets
import smtplib
import uuid
from email.message import EmailMessage
from html import escape
from pathlib import Path

import qrcode
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import SessionLocal
from ..models import (
    Notification,
    NotificationChannel,
    NotificationStatus,
    Order,
    OrderStatus,
    Ticket,
    utcnow,
)
from .audit import log

logger = logging.getLogger(__name__)


def sign_ticket(code: str, settings: Settings) -> str:
    sig = hmac.new(settings.ticket_secret.encode(), code.encode(), hashlib.sha256).hexdigest()[:16]
    return f"{code}.{sig}"


def verify_ticket_payload(payload: str, settings: Settings) -> str | None:
    """Return the ticket code if the QR payload is genuine."""
    code, _, _ = payload.partition(".")
    return code if hmac.compare_digest(sign_ticket(code, settings), payload) else None


def qr_png(data: str) -> bytes:
    buf = io.BytesIO()
    qrcode.make(data).save(buf, format="PNG")
    return buf.getvalue()


def issue_tickets(db: Session, order: Order, settings: Settings) -> list[Ticket]:
    tickets = []
    for item in order.items:
        if item.ticket is None:
            code = f"{order.order_code}-{secrets.token_hex(3).upper()}"
            item.ticket = Ticket(order_item_id=item.id, ticket_code=code, qr_payload=sign_ticket(code, settings))
            db.add(item.ticket)
        tickets.append(item.ticket)
    db.flush()
    return tickets


def build_email(order: Order, tickets: list[Ticket], settings: Settings) -> EmailMessage:
    show = order.show
    msg = EmailMessage()
    msg["Subject"] = f"E-tiket {show.event.title} - {order.order_code}"
    msg["From"] = settings.email_from
    msg["To"] = order.buyer.email
    when = show.starts_at.strftime("%d %b %Y %H:%M")
    rows = "".join(
        f"<li>Kursi <b>{escape(t.order_item.show_seat.seat.label)}</b> - kode {escape(t.ticket_code)}</li>"
        for t in tickets
    )
    msg.set_content(
        f"Halo {order.buyer.full_name},\n\nPembayaran pesanan {order.order_code} berhasil.\n"
        f"{show.event.title}, {when}, {show.venue.name}.\n"
        + "\n".join(f"- {t.order_item.show_seat.seat.label}: {t.ticket_code}" for t in tickets)
        + "\n\nTunjukkan QR code terlampir saat masuk.\n"
    )
    imgs = "".join(
        f'<p>{escape(t.order_item.show_seat.seat.label)}<br><img src="cid:qr{i}" width="180"></p>'
        for i, t in enumerate(tickets)
    )
    msg.add_alternative(
        f"<p>Halo {escape(order.buyer.full_name)},</p><p>Pembayaran pesanan <b>{order.order_code}</b> "
        f"berhasil.</p><p><b>{escape(show.event.title)}</b><br>{when}<br>{escape(show.venue.name)}</p>"
        f"<ul>{rows}</ul><p>Tunjukkan QR code berikut saat masuk:</p>{imgs}"
        f"<p>Salam,<br>{escape(settings.theater_name)}</p>",
        subtype="html",
    )
    html_part = msg.get_payload()[1]
    for i, t in enumerate(tickets):
        html_part.add_related(qr_png(t.qr_payload), "image", "png", cid=f"<qr{i}>")
    for t in tickets:
        msg.add_attachment(qr_png(t.qr_payload), maintype="image", subtype="png",
                           filename=f"tiket-{t.order_item.show_seat.seat.label}.png")
    return msg


def send_email(msg: EmailMessage, settings: Settings, name: str) -> None:
    if settings.email_backend == "smtp":
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
            if settings.smtp_starttls:
                s.starttls()
            if settings.smtp_username:
                s.login(settings.smtp_username, settings.smtp_password)
            s.send_message(msg)
    else:
        out = Path(settings.email_outbox_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{name}.eml").write_bytes(bytes(msg))


def deliver_order(order_id: uuid.UUID, settings: Settings) -> None:
    """Issue tickets and email them. Own DB session: runs as a background task.
    WhatsApp delivery is a later step; add another channel here."""
    with SessionLocal() as db:
        order = db.scalars(select(Order).where(Order.id == order_id)).one()
        if order.status != OrderStatus.PAID:
            return
        tickets = issue_tickets(db, order, settings)
        log(db, "system", "TICKETS_ISSUED", order_id=order.id, count=len(tickets))
        notif = Notification(order_id=order.id, channel=NotificationChannel.EMAIL, recipient=order.buyer.email)
        db.add(notif)
        db.commit()
        try:
            send_email(build_email(order, tickets, settings), settings, order.order_code)
            notif.status, notif.sent_at = NotificationStatus.SENT, utcnow()
            log(db, "system", "TICKET_EMAIL_SENT", order_id=order.id)
        except Exception as e:  # keep the order PAID; admin can resend
            logger.exception("sending e-ticket failed")
            notif.status, notif.error_message = NotificationStatus.FAILED, str(e)[:1000]
            log(db, "system", "TICKET_EMAIL_FAILED", order_id=order.id, error=e)
        db.commit()
