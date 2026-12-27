"""Admin CMS: edit productions (title, synopsis, poster), schedules, seat prices,
uploaded pictures and website content. All actions are written to audit_logs.

Price rule: changing a show's price changes show_seats.price, which is only read when
a buyer *holds* seats. Held and paid orders keep the price copied into
order_items.price / orders.total_amount at hold time, so they are never affected."""

import uuid
from collections import defaultdict

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from ..auth import current_admin
from ..config import Settings, get_settings
from ..db import get_db
from ..models import AdminTimeEntry, AdminUser, AuditLog, Event, Order, Seat, Show, ShowClass, ShowSeat
from ..schemas import AdminShowDetail, ClassPrice, EventUpdate, PricesIn, ShowClassesIn, ShowUpdate, SiteIn
from ..services.layout import show_classes
from ..services.audit import log
from ..services.site import set_values, site_content
from ..services.tickets import check_in_window
from ..storage import ImageError, clean_image, get_storage
from .common import effective_status, load_seats, public_layout, seat_out

router = APIRouter(prefix="/api/admin", tags=["admin-cms"])


def _404(what: str = "Data"):
    raise HTTPException(404, f"{what} tidak ditemukan")


# ---------- pictures ----------

@router.post("/uploads", status_code=201)
async def upload_image(file: UploadFile = File(...), admin: AdminUser = Depends(current_admin),
                       s: Settings = Depends(get_settings)):
    """Upload a picture (JPG/PNG/WEBP). Returns {url}; put that URL in a poster or
    site setting. The file is checked and re-encoded before it is stored."""
    data = await file.read(s.upload_max_mb * 1024 * 1024 + 1)
    try:
        clean, ext = clean_image(data, s.upload_max_mb)
    except ImageError as e:
        raise HTTPException(422, str(e)) from e
    return {"url": get_storage(s).save(clean, ext)}


def _drop_old_upload(old: str | None, new: str | None, db: Session, s: Settings) -> None:
    """Delete a replaced uploaded picture unless something else still uses it."""
    if not old or old == new:
        return
    still_used = db.scalar(select(func.count()).select_from(Event).where(Event.poster_url == old))
    if not still_used and old not in site_content(db, s).values():
        get_storage(s).delete(old)


# ---------- productions (events) ----------

@router.get("/events/{event_id}")
def get_event(event_id: uuid.UUID, db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    e = db.get(Event, event_id) or _404("Produksi")
    shows = sorted(e.shows, key=lambda x: (x.starts_at, x.id))
    return {"id": e.id, "title": e.title, "description": e.description, "poster_url": e.poster_url,
            "shows": [_show_detail(db, sh) for sh in shows]}


@router.patch("/events/{event_id}")
def update_event(event_id: uuid.UUID, body: EventUpdate, db: Session = Depends(get_db),
                 admin: AdminUser = Depends(current_admin), s: Settings = Depends(get_settings)):
    e = db.get(Event, event_id) or _404("Produksi")
    changes = body.model_dump(exclude_unset=True)
    old_poster = e.poster_url
    if "title" in changes and changes["title"]:
        e.title = changes["title"].strip()
    if "description" in changes:
        e.description = (changes["description"] or "").strip() or None
    if "poster_url" in changes:
        e.poster_url = changes["poster_url"] or None
    log(db, admin.email, "EVENT_UPDATED", event_id=e.id, fields=",".join(changes))
    db.flush()
    _drop_old_upload(old_poster, e.poster_url, db, s)
    db.commit()
    return {"ok": True}


@router.delete("/events/{event_id}")
def delete_event(event_id: uuid.UUID, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin),
                 s: Settings = Depends(get_settings)):
    e = db.get(Event, event_id) or _404("Produksi")
    if e.shows:
        raise HTTPException(409, "Hapus dulu semua jadwal produksi ini")
    if db.scalar(select(func.count()).select_from(AdminTimeEntry).where(AdminTimeEntry.event_id == e.id)):
        raise HTTPException(409, "Produksi ini punya catatan jam kerja (metrik skripsi), jadi tidak dihapus")
    poster = e.poster_url
    db.execute(AuditLog.__table__.update().where(AuditLog.event_id == e.id).values(event_id=None))
    db.delete(e)
    log(db, admin.email, "EVENT_DELETED", title=e.title)
    db.flush()
    _drop_old_upload(poster, None, db, s)
    db.commit()
    return {"ok": True}


# ---------- schedules (shows) and prices ----------

def _show_detail(db: Session, sh: Show) -> AdminShowDetail:
    seats = db.scalars(select(ShowSeat).where(ShowSeat.show_id == sh.id)).all()
    by_class: dict = defaultdict(list)
    for x in seats:
        by_class[x.class_id].append(x)
    prices = [ClassPrice(seat_class=c.name, price=c.price, seats=len(by_class[c.id]), id=c.id, color=c.color,
                         sold_or_held=sum(1 for x in by_class[c.id] if effective_status(x) != "AVAILABLE"))
              for c in show_classes(db, sh.id)]
    orders = db.scalar(select(func.count()).select_from(Order).where(Order.show_id == sh.id))
    opens, closes = check_in_window(sh, get_settings())
    return AdminShowDetail(id=sh.id, event_id=sh.event_id, venue_id=sh.venue_id, venue_name=sh.venue.name,
                           starts_at=sh.starts_at, sales_open_at=sh.sales_open_at,
                           sales_close_at=sh.sales_close_at, check_in_opens_at=opens, check_in_closes_at=closes,
                           check_in_custom=bool(sh.check_in_opens_at or sh.check_in_closes_at),
                           status=sh.status, order_count=orders or 0,
                           prices=prices)


@router.get("/shows/{show_id}/detail", response_model=AdminShowDetail)
def get_show_detail(show_id: uuid.UUID, db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    return _show_detail(db, db.get(Show, show_id) or _404("Jadwal"))


@router.patch("/shows/{show_id}", response_model=AdminShowDetail)
def update_show(show_id: uuid.UUID, body: ShowUpdate, db: Session = Depends(get_db),
                admin: AdminUser = Depends(current_admin)):
    sh = db.get(Show, show_id) or _404("Jadwal")
    changes = body.model_dump(exclude_unset=True)
    if "starts_at" in changes and changes["starts_at"] is None:
        raise HTTPException(422, "Tanggal pentas wajib diisi")
    if "starts_at" in changes:
        # Scan times the admin set for this show move along with it.
        moved = changes["starts_at"] - sh.starts_at
        for k in ("check_in_opens_at", "check_in_closes_at"):
            if k not in changes and getattr(sh, k):
                changes[k] = getattr(sh, k) + moved
    for k, v in changes.items():
        setattr(sh, k, v)
    opens, closes = check_in_window(sh, get_settings())
    if not (opens <= sh.starts_at <= closes and opens < closes):
        db.rollback()
        raise HTTPException(422, "Scan tiket harus mulai sebelum pentas dimulai dan selesai setelah pentas dimulai")
    if sh.sales_open_at and sh.sales_close_at and sh.sales_open_at >= sh.sales_close_at:
        raise HTTPException(422, "Penjualan harus dibuka sebelum ditutup")
    log(db, admin.email, "SHOW_UPDATED", event_id=sh.event_id, show=sh.id,
        **{k: v.isoformat() if v else None for k, v in changes.items()})
    db.commit()
    db.refresh(sh)
    return _show_detail(db, sh)


@router.put("/shows/{show_id}/prices", response_model=AdminShowDetail)
def set_prices(show_id: uuid.UUID, body: PricesIn, db: Session = Depends(get_db),
               admin: AdminUser = Depends(current_admin)):
    """New price per seat class for this show. Applies to the next buyers only:
    orders already held or paid keep the price they were given (order_items.price)."""
    sh = db.get(Show, show_id) or _404("Jadwal")
    classes = {c.name: c for c in show_classes(db, sh.id)}
    unknown = set(body.prices) - set(classes)
    if unknown:
        raise HTTPException(422, f"Kelas kursi tidak ada di jadwal ini: {', '.join(sorted(unknown))}")
    for name, price in body.prices.items():
        c = classes[name]
        c.price = price
        db.execute(ShowSeat.__table__.update()
                   .where(ShowSeat.show_id == sh.id, ShowSeat.class_id == c.id).values(price=price))
    log(db, admin.email, "SHOW_PRICES_UPDATED", event_id=sh.event_id, show=sh.id,
        **{k: str(v) for k, v in body.prices.items()})
    db.commit()
    db.expire_all()
    return _show_detail(db, sh)


@router.get("/shows/{show_id}/classes")
def get_show_classes(show_id: uuid.UUID, db: Session = Depends(get_db), _: AdminUser = Depends(current_admin)):
    """Classes of one show + its seat map, for the class painter."""
    sh = db.get(Show, show_id) or _404("Jadwal")
    seats = load_seats(db, sh.id)
    return {"show": _show_detail(db, sh), "event_title": sh.event.title,
            "seats": [seat_out(x) for x in seats], "layout": public_layout(sh)}


@router.put("/shows/{show_id}/classes", response_model=AdminShowDetail)
def put_show_classes(show_id: uuid.UUID, body: ShowClassesIn, db: Session = Depends(get_db),
                     admin: AdminUser = Depends(current_admin)):
    """Rename / add / remove / re-price this show's classes and move seats between
    them. Seats that are held or sold keep their class (their ticket already says
    it). Prices apply to the next buyers only, as everywhere else."""
    sh = db.get(Show, show_id) or _404("Jadwal")
    names = [c.name.strip() for c in body.classes]
    if any(not n for n in names):
        raise HTTPException(422, "Nama kelas tidak boleh kosong")
    if len({n.lower() for n in names}) != len(names):
        raise HTTPException(422, "Nama kelas tidak boleh sama")
    keys = [c.key for c in body.classes]
    if len(set(keys)) != len(keys):
        raise HTTPException(422, "Kunci kelas ganda")

    # Same lock as booking: nobody can hold a seat of this show while classes change.
    seats = {x.id: x for x in db.scalars(select(ShowSeat).where(ShowSeat.show_id == sh.id)
                                         .options(selectinload(ShowSeat.seat))
                                         .order_by(ShowSeat.id).with_for_update()).all()}
    existing = {c.id: c for c in show_classes(db, sh.id)}
    for c in body.classes:
        if c.id is not None and c.id not in existing:
            raise HTTPException(422, "Kelas tidak ditemukan di jadwal ini")

    # rename in two steps so swapping two names does not hit the UNIQUE constraint
    for i, c in enumerate(existing.values()):
        c.name = f"~{i}"
    db.flush()
    by_key: dict[str, ShowClass] = {}
    for i, (c, name) in enumerate(zip(body.classes, names)):
        row = existing.get(c.id) if c.id else None
        if row is None:
            row = ShowClass(show_id=sh.id, name=name, price=c.price, color=c.color, sort_order=i)
            db.add(row)
        row.name, row.price, row.color, row.sort_order = name, c.price, c.color, i
        by_key[c.key] = row
    db.flush()

    stuck = []
    for seat_id, key in body.assign.items():
        x = seats.get(seat_id)
        if x is None:
            raise HTTPException(422, "Kursi tidak ditemukan di jadwal ini")
        if key not in by_key:
            raise HTTPException(422, f"Kelas '{key}' tidak dikenal")
        target = by_key[key]
        if x.class_id != target.id:
            if effective_status(x) != "AVAILABLE":
                stuck.append(x.seat.label)
                continue
            x.class_id = target.id
    if stuck:
        db.rollback()
        raise HTTPException(409, "Kursi yang sedang dipesan atau sudah terjual tidak bisa pindah kelas: "
                                 + ", ".join(sorted(stuck)[:20]))
    for x in seats.values():
        cls = next((c for c in by_key.values() if c.id == x.class_id), None)
        if cls is None:
            old = existing.get(x.class_id)
            db.rollback()
            raise HTTPException(422, f"Kelas {old.name if old else '?'} masih punya kursi. Pindahkan kursinya dulu "
                                     "ke kelas lain sebelum menghapus kelas ini.")
        if x.price != cls.price:
            x.price = cls.price
    kept = {c.id for c in by_key.values()}
    for c in existing.values():
        if c.id not in kept:
            db.delete(c)
    log(db, admin.email, "SHOW_CLASSES_UPDATED", event_id=sh.event_id, show=sh.id,
        classes=", ".join(f"{c.name}={c.price}" for c in by_key.values()), moved=len(body.assign))
    db.commit()
    db.expire_all()
    return _show_detail(db, sh)


@router.delete("/shows/{show_id}")
def delete_show(show_id: uuid.UUID, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin)):
    sh = db.get(Show, show_id) or _404("Jadwal")
    if db.scalar(select(func.count()).select_from(Order).where(Order.show_id == sh.id)):
        raise HTTPException(409, "Jadwal ini sudah punya pesanan. Ubah statusnya ke Ditutup saja.")
    db.execute(delete(ShowSeat).where(ShowSeat.show_id == sh.id))
    db.execute(delete(ShowClass).where(ShowClass.show_id == sh.id))
    log(db, admin.email, "SHOW_DELETED", event_id=sh.event_id, show=sh.id, starts_at=sh.starts_at.isoformat())
    db.delete(sh)
    db.commit()
    return {"ok": True}


# ---------- website content ----------

@router.get("/site")
def get_site(db: Session = Depends(get_db), _: AdminUser = Depends(current_admin),
             s: Settings = Depends(get_settings)):
    classes = sorted(set(db.scalars(select(Seat.seat_class).distinct())) | set(s.seat_prices)
                     | set(site_content(db, s)["default_seat_prices"]))
    return {**site_content(db, s), "seat_classes": classes,
            "env_defaults": {"theater_logo_url": s.theater_logo_url, "theater_tagline": s.theater_tagline,
                             "default_seat_prices": s.seat_prices}}


@router.put("/site")
def update_site(body: SiteIn, db: Session = Depends(get_db), admin: AdminUser = Depends(current_admin),
                s: Settings = Depends(get_settings)):
    changes = body.model_dump(exclude_unset=True)
    if changes.get("default_seat_prices"):
        changes["default_seat_prices"] = {k: str(v) for k, v in changes["default_seat_prices"].items()}
    before = site_content(db, s)
    set_values(db, changes)
    log(db, admin.email, "SITE_UPDATED", fields=",".join(changes))
    db.flush()
    for key in ("hero_image_url", "theater_logo_url"):
        if key in changes:
            _drop_old_upload(before[key], changes[key], db, s)
    db.commit()
    return site_content(db, s)
