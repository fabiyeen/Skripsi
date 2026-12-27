"""Admin API (JWT). Dashboard data, show setup, refunds, check-in, metrics."""

import csv
import io
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..auth import DUMMY_HASH, create_token, current_admin, verify_password
from ..config import Settings, get_settings
from ..db import get_db
from ..models import (
    AdminTaskCategory,
    AdminTimeEntry,
    AdminUser,
    AuditLog,
    Event,
    NotificationStatus,
    Order,
    OrderStatus,
    Seat,
    Show,
    ShowSeat,
    ShowStatus,
    Ticket,
    Venue,
)
from ..schemas import (
    AdminOrderOut,
    AdminSeatOut,
    CancelIn,
    CheckInIn,
    EventCreate,
    LoginIn,
    ShowCreate,
    ShowStatusIn,
    ShowSummary,
    TimeEntryIn,
    TimeEntryOut,
    VenueCreate,
    VenueLayoutIn,
)
from ..ratelimit import limit_login
from ..services import booking, layout, metrics
from ..services.audit import log
from ..services.site import default_prices
from ..services.tickets import check_in_refusal, check_in_window, queue_delivery, verify_ticket_payload
from .common import load_seats, order_seats, seat_out, show_summary, ticket_status

router = APIRouter(prefix="/api/admin", tags=["admin"])
auth_router = APIRouter(prefix="/api/admin", tags=["admin"])


@auth_router.post("/login", dependencies=[Depends(limit_login)])
def login(body: LoginIn, db: Session = Depends(get_db)):
    admin = db.scalars(select(AdminUser).where(AdminUser.email == body.email.strip().lower())).one_or_none()
    # Check a dummy hash for unknown emails too, so the answer time does not reveal
    # which emails are admin accounts.
    ok = verify_password(body.password, admin.password_hash if admin else DUMMY_HASH)
    if admin is None or not ok:
        raise HTTPException(401, "Email atau kata sandi salah")
    return {"access_token": create_token(admin), "token_type": "bearer",
            "admin": {"email": admin.email, "full_name": admin.full_name, "role": admin.role}}


@router.get("/me")
def me(admin: AdminUser = Depends(current_admin)):
    return {"email": admin.email, "full_name": admin.full_name, "role": admin.role}


# ---------- setup: venues, events, shows ----------

def _venue_row(db: Session, v: Venue) -> dict:
    show_count = db.scalar(select(func.count()).select_from(Show).where(Show.venue_id == v.id)) or 0
    order_count = db.scalar(select(func.count()).select_from(Order).join(Show, Show.id == Order.show_id)
                            .where(Show.venue_id == v.id)) or 0
    colors = layout.venue_colors(v)
    names = sorted({x.seat_class for x in v.seats})
    return {"id": v.id, "name": v.name, "address": v.address, "seat_count": len(v.seats),
            "seat_classes": names, "class_colors": {n: colors.get(n) for n in names},
            "class_prices": {n: str(p) for n, p in layout.venue_prices(v).items() if n in names},
            "show_count": show_count, "order_count": order_count}


@router.get("/venues")
def list_venues(db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    return [_venue_row(db, v) for v in db.scalars(select(Venue).order_by(Venue.name))]


@router.post("/venues", status_code=201)
def create_venue(body: VenueCreate, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin)):
    """Simple rectangular layout (rows x seats). The drawn editor uses /venues/layout."""
    v = Venue(name=body.name, address=body.address)
    db.add(v)
    layout.make_grid_seats(v, body.section, body.rows, body.seats_per_row, body.vip_rows)
    db.flush()
    log(db, admin.email, "VENUE_CREATED", venue=v.name)
    db.commit()
    return {"id": v.id}


@router.get("/venues/{venue_id}")
def get_venue(venue_id: uuid.UUID, db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    """The drawing for the editor, plus which seats are locked (in an order)."""
    v = db.get(Venue, venue_id)
    if v is None:
        raise HTTPException(404, "Gedung tidak ditemukan")
    locked = layout.locked_seat_ids(db, v.id)
    return {**_venue_row(db, v), "layout": v.layout,
            "locked_keys": sorted(s.layout_key for s in v.seats if s.id in locked and s.layout_key)}


@router.post("/venues/layout", status_code=201)
def create_drawn_venue(body: VenueLayoutIn, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin),
                       s: Settings = Depends(get_settings)):
    v = Venue(name=body.name.strip(), address=(body.address or "").strip() or None)
    db.add(v)
    db.flush()
    layout.save_layout(db, v, body.layout, body.seats, default_prices(db, s))
    log(db, admin.email, "VENUE_CREATED", venue=v.name, seats=len(body.seats))
    db.commit()
    return {"id": v.id, "notes": []}


@router.put("/venues/{venue_id}/layout")
def update_drawn_venue(venue_id: uuid.UUID, body: VenueLayoutIn, db: Session = Depends(get_db),
                       admin: AdminUser = Depends(current_admin), s: Settings = Depends(get_settings)):
    v = db.get(Venue, venue_id)
    if v is None:
        raise HTTPException(404, "Gedung tidak ditemukan")
    try:
        v.name, v.address = body.name.strip(), (body.address or "").strip() or None
        notes = layout.save_layout(db, v, body.layout, body.seats, default_prices(db, s))
        log(db, admin.email, "VENUE_LAYOUT_UPDATED", venue=v.name, seats=len(body.seats))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"id": v.id, "notes": notes}


@router.delete("/venues/{venue_id}")
def delete_venue(venue_id: uuid.UUID, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin)):
    v = db.get(Venue, venue_id)
    if v is None:
        raise HTTPException(404, "Gedung tidak ditemukan")
    if db.scalar(select(func.count()).select_from(Show).where(Show.venue_id == v.id)):
        raise HTTPException(409, "Gedung ini dipakai jadwal. Hapus jadwalnya dulu.")
    db.execute(delete(Seat).where(Seat.venue_id == v.id))
    db.delete(v)
    log(db, admin.email, "VENUE_DELETED", venue=v.name)
    db.commit()
    return {"ok": True}


@router.get("/events")
def list_events(db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    return [{"id": e.id, "title": e.title, "description": e.description, "poster_url": e.poster_url,
             "shows": [str(s.id) for s in e.shows],
             "schedule": [{"id": s.id, "starts_at": s.starts_at, "status": s.status}
                          for s in sorted(e.shows, key=lambda x: (x.starts_at, x.id))]}
            for e in db.scalars(select(Event).order_by(Event.created_at.desc()))]


@router.post("/events", status_code=201)
def create_event(body: EventCreate, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin)):
    e = Event(**body.model_dump(), created_by=admin.id)
    db.add(e)
    db.flush()
    log(db, admin.email, "EVENT_CREATED", event_id=e.id)
    db.commit()
    return {"id": e.id}


@router.post("/shows", status_code=201)
def create_show(body: ShowCreate, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin),
                s: Settings = Depends(get_settings)):
    venue = db.get(Venue, body.venue_id)
    if venue is None or db.get(Event, body.event_id) is None:
        raise HTTPException(404, "Venue atau event tidak ditemukan")
    # typed prices win, then the venue's default per class, then the site default
    prices = {**layout.show_default_prices(venue, default_prices(db, s)), **(body.prices or {})}
    show = Show(event_id=body.event_id, venue_id=body.venue_id, starts_at=body.starts_at,
                sales_open_at=body.sales_open_at, sales_close_at=body.sales_close_at, status=ShowStatus.DRAFT)
    db.add(show)
    db.flush()
    layout.create_show_inventory(db, show, venue, prices)
    log(db, admin.email, "SHOW_CREATED", event_id=body.event_id, show=show.id)
    db.commit()
    return {"id": show.id}


@router.get("/shows", response_model=list[ShowSummary])
def admin_shows(db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    shows = db.scalars(select(Show).order_by(Show.starts_at)).all()
    return [show_summary(sh, load_seats(db, sh.id)) for sh in shows]


@router.post("/shows/{show_id}/status")
def set_show_status(show_id: uuid.UUID, body: ShowStatusIn, db: Session = Depends(get_db),
                    admin: AdminUser = Depends(current_admin)):
    if body.status not in ShowStatus.__members__:
        raise HTTPException(422, f"Status harus salah satu dari {list(ShowStatus.__members__)}")
    show = db.get(Show, show_id) or _404()
    show.status = body.status
    log(db, admin.email, "SHOW_STATUS", event_id=show.event_id, show=show.id, status=body.status)
    db.commit()
    return {"ok": True}


def _404():
    raise HTTPException(404, "Tidak ditemukan")


# ---------- dashboard: seat map and buyers ----------

@router.get("/shows/{show_id}/seats", response_model=list[AdminSeatOut])
def admin_seat_map(show_id: uuid.UUID, db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    seats = load_seats(db, show_id)
    orders = {o.id: o for o in db.scalars(select(Order).where(Order.show_id == show_id))}
    out = []
    for s in seats:
        base = seat_out(s).model_dump()
        o = orders.get(s.order_id) if s.order_id and base["status"] != "AVAILABLE" else None
        checked = False
        if o is not None:
            item = next((i for i in o.items if i.show_seat_id == s.id), None)
            checked = bool(item and item.ticket and item.ticket.checked_in_at)
        out.append(AdminSeatOut(**base, order_code=o.order_code if o else None,
                                buyer_name=o.buyer.full_name if o else None,
                                buyer_email=o.buyer.email if o else None,
                                buyer_phone=o.buyer.phone_wa if o else None, checked_in=checked))
    return out


def _admin_order(o: Order, s: Settings) -> AdminOrderOut:
    sent = [n.sent_at for n in o.notifications if n.status == NotificationStatus.SENT and n.sent_at]
    settled = next((p for p in o.payments if p.status == "SETTLED"), None)
    return AdminOrderOut(
        id=o.id, order_code=o.order_code, status=o.status, total_amount=o.total_amount,
        seats=order_seats(o), seat_count=o.seat_count or len(o.items),
        checked_in_count=sum(1 for i in o.items if i.ticket and i.ticket.checked_in_at),
        check_in_closed=booking.now() >= check_in_window(o.show, s)[1], buyer_name=o.buyer.full_name,
        buyer_email=o.buyer.email, buyer_phone=o.buyer.phone_wa, extra_fields=o.extra_fields or {},
        created_at=o.created_at, paid_at=o.paid_at, ticket_sent_at=min(sent) if sent else None,
        payment_method=settled.method if settled else None, ticket_status=ticket_status(o),
    )


@router.get("/shows/{show_id}/orders", response_model=list[AdminOrderOut])
def admin_orders(show_id: uuid.UUID, status: str | None = None, db: Session = Depends(get_db),
                 _: AdminUser = Depends(current_admin), s: Settings = Depends(get_settings)):
    q = select(Order).where(Order.show_id == show_id).order_by(Order.created_at.desc())
    if status:
        q = q.where(Order.status == status)
    return [_admin_order(o, s) for o in db.scalars(q)]


@router.get("/shows/{show_id}/orders.csv")
def export_orders(show_id: uuid.UUID, db: Session = Depends(get_db), _: AdminUser = Depends(current_admin),
                  s: Settings = Depends(get_settings)):
    """Buyer list as CSV (replaces the manual Excel recap)."""
    extra_keys = [f.key for f in s.form_extra_fields]
    buf = io.StringIO()
    buf.write("\ufeff")  # BOM: without it Excel garbles names like "José"
    w = csv.writer(buf)
    w.writerow(["order_code", "status", "seats", "seat_count", "total", "name", "email", "phone_wa",
                "created_at", "paid_at", "ticket_sent_at", "checked_in", *extra_keys])
    q = select(Order).where(Order.show_id == show_id).order_by(Order.created_at)
    for o in (_admin_order(x, s) for x in db.scalars(q)):
        w.writerow([_csv_safe(x) for x in [o.order_code, o.status, ", ".join(o.seats), o.seat_count, f"{o.total_amount:.0f}", o.buyer_name, o.buyer_email,
                    o.buyer_phone or "", _wib(o.created_at), _wib(o.paid_at), _wib(o.ticket_sent_at), o.checked_in_count,
                    *[o.extra_fields.get(k, "") for k in extra_keys]]])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="orders-{show_id}.csv"'})


def _wib(t: datetime | None) -> str:
    """Theatre local time, in a form Excel and Sheets read as a date."""
    return t.astimezone(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S") if t else ""


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value) -> str:
    """Excel/Sheets run a cell that starts with = + - @ as a formula. Buyers type their
    own name and form answers, so a name like =HYPERLINK(...) could run when the admin
    opens the CSV. Such cells get a leading ' (shown as text). Phone numbers like
    +62812... and plain negative numbers are left alone."""
    v = "" if value is None else str(value)
    if v.startswith(_FORMULA_START) and not v.replace(" ", "").replace("-", "").lstrip("+").isdigit():
        return "'" + v
    return v


# ---------- exceptions: cancel/refund, resend, check-in ----------

@router.post("/orders/{order_id}/cancel")
def cancel(order_id: uuid.UUID, body: CancelIn, db: Session = Depends(get_db),
           admin: AdminUser = Depends(current_admin)):
    o = booking.cancel_order(db, order_id, admin.email, body.reason)
    return {"ok": True, "status": o.status}


@router.post("/orders/{order_id}/resend-ticket")
def resend(order_id: uuid.UUID, bg: BackgroundTasks, db: Session = Depends(get_db),
           admin: AdminUser = Depends(current_admin), s: Settings = Depends(get_settings)):
    o = db.get(Order, order_id) or _404()
    if o.status != OrderStatus.PAID:
        raise HTTPException(409, "Hanya pesanan PAID yang punya tiket")
    log(db, admin.email, "TICKET_RESEND", order_id=o.id)
    db.commit()
    queue_delivery(bg, o.id, s)
    return {"ok": True}


@router.post("/tickets/check-in")
def check_in(body: CheckInIn, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin),
             s: Settings = Depends(get_settings)):
    code = verify_ticket_payload(body.payload.strip(), s)
    if code is None:
        raise HTTPException(400, "QR tidak valid")
    t = db.scalars(select(Ticket).where(Ticket.ticket_code == code).with_for_update()).one_or_none()
    if t is None:
        raise HTTPException(404, "Tiket tidak ditemukan")
    order = t.order_item.order
    if order.status != OrderStatus.PAID:
        raise HTTPException(409, f"Pesanan berstatus {order.status}")
    already = t.checked_in_at is not None
    show, seat = order.show, t.order_item.show_seat.seat.label
    if not already:
        refusal = check_in_refusal(show, s, booking.now())
        if refusal:
            raise booking.BookingError(refusal[1], 409, {
                "reason": refusal[0], "seat": seat, "buyer": order.buyer.full_name,
                "show_title": show.event.title, "show_starts_at": show.starts_at.isoformat()})
        t.checked_in_at = booking.now()
        log(db, admin.email, "TICKET_CHECKED_IN", order_id=order.id, ticket=code)
    db.commit()
    return {"ticket_code": code, "seat": seat, "buyer": order.buyer.full_name,
            "show_title": show.event.title, "show_starts_at": show.starts_at,
            "already_checked_in": already, "checked_in_at": t.checked_in_at}


# ---------- metrics ----------

@router.get("/time-entries", response_model=list[TimeEntryOut])
def list_time_entries(event_id: uuid.UUID, db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    rows = db.execute(select(AdminTimeEntry, AdminUser.email).join(AdminUser)
                      .where(AdminTimeEntry.event_id == event_id).order_by(AdminTimeEntry.worked_on)).all()
    return [TimeEntryOut(id=e.id, event_id=e.event_id, category=e.category, minutes=e.minutes, note=e.note,
                         worked_on=e.worked_on, admin_email=email, created_at=e.created_at) for e, email in rows]


@router.post("/time-entries", status_code=201)
def add_time_entry(body: TimeEntryIn, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin)):
    if body.category not in AdminTaskCategory.__members__:
        raise HTTPException(422, f"Kategori harus salah satu dari {list(AdminTaskCategory.__members__)}")
    data = body.model_dump(exclude_none=True)
    e = AdminTimeEntry(**data, admin_id=admin.id)
    db.add(e)
    db.commit()
    return {"id": e.id}


@router.delete("/time-entries/{entry_id}")
def delete_time_entry(entry_id: uuid.UUID, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin)):
    """Undo a mistyped entry. Logged, so the thesis data stays traceable."""
    e = db.get(AdminTimeEntry, entry_id) or _404()
    log(db, admin.email, "TIME_ENTRY_DELETED", event_id=e.event_id, category=e.category, minutes=e.minutes, note=e.note)
    db.delete(e)
    db.commit()
    return {"ok": True}


@router.get("/metrics")
def get_metrics(event_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                _: AdminUser = Depends(current_admin)):
    out = {"processing_time": metrics.processing_times(db, event_id)}
    if event_id:
        out["admin_hours"] = metrics.admin_hours(db, event_id)
    return out


@router.get("/audit")
def audit(order_id: uuid.UUID | None = None, limit: int = 100, db: Session = Depends(get_db),
          _: AdminUser = Depends(current_admin)):
    q = select(AuditLog).order_by(AuditLog.at.desc()).limit(min(limit, 1000))
    if order_id:
        q = q.where(AuditLog.order_id == order_id)
    return [{"at": a.at, "actor": a.actor, "action": a.action, "order_id": a.order_id, "detail": a.detail}
            for a in db.scalars(q)]
