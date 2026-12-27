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
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape
from pathlib import Path

import qrcode
from fastapi import BackgroundTasks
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
    Show,
    Ticket,
    utcnow,
)
from .audit import log
from .layout import display_name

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


GOLD = "#c9a24a"
INK = "#0e0c0a"
PAPER = "#f3ead6"
SERIF = "Georgia, 'Times New Roman', serif"
SANS = "-apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"

DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
          "September", "Oktober", "November", "Desember"]


def _when(dt) -> tuple[str, str]:
    """Indonesian date and time, in the theater's local time (WIB)."""
    local = dt.astimezone(timezone(timedelta(hours=7)))
    return (f"{DAYS[local.weekday()]}, {local.day} {MONTHS[local.month - 1]} {local.year}",
            local.strftime("%H.%M") + " WIB")


def check_in_window(show: Show, settings: Settings) -> tuple[datetime, datetime]:
    """When tickets of this show can be scanned. Follows the show, so moving a show to
    another time also moves the window of tickets that were already sent."""
    opens = show.starts_at - timedelta(minutes=settings.check_in_opens_minutes_before)
    closes = opens + timedelta(minutes=settings.check_in_window_minutes)
    return show.check_in_opens_at or opens, show.check_in_closes_at or closes


def _at(t: datetime, today: datetime) -> str:
    """"pukul 18.00 WIB", with the date in front when it is not today's."""
    date, time = _when(t)
    return f"pukul {time}" if date == _when(today)[0] else f"{date} pukul {time}"


def scan_times(show: Show, settings: Settings) -> str:
    """The scan window in words, for the e-ticket."""
    opens, closes = check_in_window(show, settings)
    show_date = _when(show.starts_at)[0]
    (d1, t1), (d2, t2) = _when(opens), _when(closes)
    if d1 == d2 == show_date:
        return f"pukul {t1} sampai {t2} pada hari pertunjukan"
    return f"{d1} pukul {t1} sampai {d2} pukul {t2}"


def check_in_refusal(show: Show, settings: Settings, t: datetime) -> tuple[str, str] | None:
    """(reason, message for the door) when a ticket of this show cannot be scanned at t."""
    opens, closes = check_in_window(show, settings)
    if opens <= t < closes:
        return None
    date, time = _when(show.starts_at)
    ticket_for = f"Tiket ini untuk {show.event.title}, {date} pukul {time}, bukan untuk saat ini."
    if t < opens:
        return "TOO_EARLY", f"{ticket_for} QR baru bisa di-scan mulai {_at(opens, t)}."
    return "TOO_LATE", f"{ticket_for} QR sudah tidak berlaku sejak {_at(closes, t)}."


def _ticket_html(i: int, t: Ticket, title: str, date: str, time: str, venue: str, name: str) -> str:
    seat = t.order_item.show_seat.seat
    return f"""
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
  style="background:{PAPER};border-radius:10px;margin:0 0 16px;border-collapse:separate">
 <tr>
  <td style="padding:20px 20px 16px;vertical-align:top;font-family:{SANS};color:{INK}">
   <div style="font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#7a6a4a">E-tiket &middot; {escape(display_name(t.order_item.show_seat.class_name))}</div>
   <div style="font-family:{SERIF};font-size:22px;line-height:1.2;margin:6px 0 12px">{escape(title)}</div>
   <table role="presentation" cellpadding="0" cellspacing="0" style="font-size:13px;color:{INK}">
    <tr><td style="padding:2px 14px 2px 0;color:#7a6a4a">Tanggal</td><td><b>{date}</b></td></tr>
    <tr><td style="padding:2px 14px 2px 0;color:#7a6a4a">Jam</td><td><b>{time}</b></td></tr>
    <tr><td style="padding:2px 14px 2px 0;color:#7a6a4a">Tempat</td><td><b>{escape(venue)}</b></td></tr>
    <tr><td style="padding:2px 14px 2px 0;color:#7a6a4a">Nama</td><td><b>{escape(name)}</b></td></tr>
   </table>
  </td>
  <td width="140" style="padding:14px 10px;vertical-align:middle;text-align:center;border-left:2px dashed #cdbf9f;font-family:{SANS};color:{INK}">
   <div style="font-size:11px;letter-spacing:2px;color:#7a6a4a">KURSI</div>
   <div style="font-family:{SERIF};font-size:34px;line-height:1;margin:2px 0 8px">{escape(seat.short_label)}</div>
   {f'<div style="font-size:13px;font-weight:bold;margin:0 0 8px">{escape(seat.section_name)}</div>' if seat.section_name else ""}
   <img src="cid:qr{i}" width="116" height="116" alt="QR tiket {escape(seat.label)}" style="display:block;margin:0 auto;background:#fff;padding:4px">
   <div style="font-size:10px;font-family:monospace;margin-top:6px">{escape(t.ticket_code)}</div>
  </td>
 </tr>
</table>"""


def build_email(order: Order, tickets: list[Ticket], settings: Settings) -> EmailMessage:
    show = order.show
    tickets = sorted(tickets, key=lambda t: (t.order_item.show_seat.seat.row_label, t.order_item.show_seat.seat.seat_number))
    title, venue, name = show.event.title, show.venue.name, order.buyer.full_name
    date, time = _when(show.starts_at)
    scan = scan_times(show, settings)
    msg = EmailMessage()
    msg["Subject"] = f"E-tiket {title} - {order.order_code}"
    msg["From"] = settings.email_from
    msg["To"] = order.buyer.email
    msg.set_content(
        f"Halo {name},\n\nPembayaran pesanan {order.order_code} berhasil.\n"
        f"{title}\n{date}, {time}\n{venue}\n\n"
        + "\n".join(f"- Kursi {t.order_item.show_seat.seat.label}: {t.ticket_code}" for t in tickets)
        + "\n\nTunjukkan QR code terlampir di pintu masuk. Satu QR berlaku untuk satu orang.\n"
        f"QR bisa di-scan {scan}.\n"
        f"\nSalam,\n{settings.theater_name}\n"
    )
    contact = []
    if settings.contact_whatsapp:
        contact.append(f'<a href="https://wa.me/{escape(settings.contact_whatsapp)}" style="color:{GOLD}">WhatsApp</a>')
    if settings.contact_instagram:
        contact.append(f'<a href="https://instagram.com/{escape(settings.contact_instagram)}" '
                       f'style="color:{GOLD}">@{escape(settings.contact_instagram)}</a>')
    order_url = f"{settings.frontend_url}/orders/{order.order_code}"
    tickets_html = "".join(_ticket_html(i, t, title, date, time, venue, name) for i, t in enumerate(tickets))
    msg.add_alternative(f"""<!DOCTYPE html>
<html lang="id"><head><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="dark light"></head><body style="margin:0;padding:0;background:{INK}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{INK}">
 <tr><td align="center" style="padding:24px 12px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px">
   <tr><td align="center" style="padding:8px 0 20px;border-bottom:1px solid #3a3020">
    <div style="font-family:{SERIF};font-size:26px;letter-spacing:6px;color:{GOLD};text-transform:uppercase">{escape(settings.theater_name)}</div>
    <div style="font-family:{SANS};font-size:12px;color:#9a8f7a;margin-top:4px">{escape(settings.theater_tagline)}</div>
   </td></tr>
   <tr><td style="padding:24px 4px 8px;font-family:{SANS};color:#efe6d2;font-size:15px;line-height:1.6">
    <p style="margin:0 0 8px">Halo {escape(name)},</p>
    <p style="margin:0 0 8px">Pembayaran pesanan <b style="color:{GOLD}">{order.order_code}</b> sudah kami terima.
    Berikut e-tiket Anda. Tunjukkan QR code di pintu masuk; satu QR berlaku untuk satu orang.
    QR bisa di-scan {scan}.</p>
   </td></tr>
   <tr><td style="padding:8px 0">{tickets_html}</td></tr>
   <tr><td style="padding:8px 4px 0;font-family:{SANS};color:#9a8f7a;font-size:13px;line-height:1.6">
    <p style="margin:0 0 6px">QR code juga terlampir sebagai gambar, jadi bisa disimpan di galeri.
    Status pesanan: <a href="{escape(order_url)}" style="color:{GOLD}">{escape(order_url)}</a></p>
    <p style="margin:0 0 6px">Sampai jumpa di gedung pertunjukan. Harap datang 30 menit sebelum pentas dimulai.</p>
    {"<p style='margin:0'>Pertanyaan? " + " &middot; ".join(contact) + "</p>" if contact else ""}
   </td></tr>
   <tr><td align="center" style="padding:24px 0 0;font-family:{SERIF};color:#6d6250;font-size:12px;letter-spacing:3px">
    {escape(settings.theater_name).upper()}
   </td></tr>
  </table>
 </td></tr>
</table></body></html>""", subtype="html")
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


def queue_delivery(bg: BackgroundTasks, order_id: uuid.UUID, settings: Settings) -> None:
    """Send the e-tickets after the response, or right now on a serverless host, which may
    pause the process as soon as the response is out."""
    if settings.serverless:
        deliver_order(order_id, settings)
    else:
        bg.add_task(deliver_order, order_id, settings)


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
