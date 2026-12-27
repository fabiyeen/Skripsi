"""Seat layouts drawn by the admin, and seat classes per show.

Venue layout
------------
The admin draws a venue in the editor (frontend/lib/layout.ts): blocks of rows that
can be moved, rotated and curved, single seats that can be dragged or removed, a
stage and text labels. The editor turns that drawing into a flat list of seats with
a position (x, y), an angle, a label (section, row, number) and a default class.
The drawing itself is kept in venues.layout so it can be opened again; the seats
table is what the rest of the system uses.

Each seat carries a layout_key ("block:row:col"). Saving a drawing matches seats by
that key, so moving or relabelling a seat keeps its id, and existing show inventory
(show_seats) and orders keep pointing at the same seat.

Protecting venues that are in use: a seat that is in any order (paid, held, expired
or cancelled), or currently held/sold, may be moved but not removed or relabelled,
because tickets and reports print its label.

Seat classes per show
---------------------
Every show has its own classes (show_classes: name, colour, price). A new show copies
the venue's default classes. The admin can then rename, add, remove and re-price
classes and move seats between classes for that show only. show_seats.price is kept
equal to the class price; that copy is what booking reads, so booking and its
double-booking guarantees (SELECT ... FOR UPDATE on show_seats) are unchanged.

Upgrading an existing database
------------------------------
The project has no Alembic. migrate() adds the new columns with
"ADD COLUMN IF NOT EXISTS" at start-up (safe to run again), and backfill() gives old
venues a drawing and positions (the same rows as before) and old shows their classes.
"""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import math
import re

from fastapi import HTTPException
from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.orm import Session, selectinload

from ..db import Base
from ..models import Order, OrderItem, Seat, SeatStatus, Show, ShowClass, ShowSeat, Venue

PALETTE = ["#3f7a5c", "#b8923f", "#4f73b3", "#a0527f", "#3f8f8f", "#b0663a", "#7d72b8", "#6f8f3a"]
SEAT_GAP = 32      # distance between seat centres in a row (layout units)
ROW_GAP = 36       # distance between rows
MAX_SEATS = 5000
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

MIGRATIONS = [
    "ALTER TABLE venues ADD COLUMN IF NOT EXISTS layout JSONB",
    "ALTER TABLE seats ADD COLUMN IF NOT EXISTS x DOUBLE PRECISION",
    "ALTER TABLE seats ADD COLUMN IF NOT EXISTS y DOUBLE PRECISION",
    "ALTER TABLE seats ADD COLUMN IF NOT EXISTS rotation DOUBLE PRECISION NOT NULL DEFAULT 0",
    "ALTER TABLE seats ADD COLUMN IF NOT EXISTS layout_key VARCHAR(60)",
    "ALTER TABLE seats ALTER COLUMN seat_class TYPE VARCHAR(40)",
    "ALTER TABLE show_seats ADD COLUMN IF NOT EXISTS class_id UUID REFERENCES show_classes(id)",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS seat_count INTEGER",
    "ALTER TABLE shows ADD COLUMN IF NOT EXISTS check_in_opens_at TIMESTAMPTZ",
    "ALTER TABLE shows ADD COLUMN IF NOT EXISTS check_in_closes_at TIMESTAMPTZ",
]


def _has_all_columns(engine: Engine) -> bool:
    """True if every column in models.py is in the database."""
    with engine.connect() as conn:
        found = {tuple(r) for r in conn.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = current_schema()"))}
    return all((t.name, c.name) in found for t in Base.metadata.tables.values() for c in t.columns)


def migrate(engine: Engine) -> None:
    """Add the columns this version needs to an older database. Each statement is a no-op
    when the column is already there, but ALTER TABLE still locks the whole table for a
    moment. On a host that starts new server copies while buyers are ordering (Vercel)
    that could block or deadlock with a booking, so an up-to-date database is left alone."""
    if _has_all_columns(engine):
        return
    for sql in MIGRATIONS:
        # One transaction each: holding locks on several tables could deadlock with a booking.
        with engine.begin() as conn:
            conn.execute(text(sql))


def display_name(name: str) -> str:
    return "Reguler" if name == "REGULAR" else name


def _norm(name: str) -> str:
    n = name.strip().lower()
    return "reguler" if n in ("regular", "reguler") else n


def price_for(name: str, prices: dict[str, Decimal]) -> Decimal | None:
    """Price for a class name from a {name: price} map, ignoring case and treating
    "REGULAR" and "Reguler" as the same class."""
    if name in prices:
        return Decimal(str(prices[name]))
    for k, v in prices.items():
        if _norm(k) == _norm(name):
            return Decimal(str(v))
    return None


def venue_colors(venue: Venue) -> dict[str, str]:
    """Class name -> colour from the venue drawing (palette order otherwise)."""
    out = {}
    for c in (venue.layout or {}).get("classes", []) or []:
        if isinstance(c, dict) and isinstance(c.get("name"), str) and HEX.match(str(c.get("color", ""))):
            out[c["name"]] = c["color"]
    return out


def venue_prices(venue: Venue) -> dict[str, Decimal]:
    """Class name -> default price set on the venue drawing (classes without one are left out)."""
    out = {}
    for c in (venue.layout or {}).get("classes", []) or []:
        if not isinstance(c, dict) or not isinstance(c.get("name"), str):
            continue
        try:
            p = Decimal(str(c.get("price")))
        except Exception:
            continue
        if p.is_finite() and 0 < p <= 100_000_000:
            out[c["name"]] = p.quantize(Decimal("1"))
    return out


def show_default_prices(venue: Venue, site_prices: dict[str, Decimal]) -> dict[str, Decimal]:
    """Prices for a new show in this venue: the venue's own default per class, else the
    site-wide default (Konten > Harga bawaan / SEAT_PRICES)."""
    return {**site_prices, **venue_prices(venue)}


def _color_for(name: str, known: dict[str, str], used: list[str]) -> str:
    if name in known:
        return known[name]
    if _norm(name) == "vip":
        return PALETTE[1]
    free = [c for c in PALETTE if c not in used]
    return (free or PALETTE)[0]


# ---------------------------------------------------------------- legacy grids

def _aisle_after(n: int) -> list[int]:
    """The old seat map put a centre aisle in rows of 10 or more seats."""
    return [math.ceil(n / 2) - 1] if n >= 10 else []


def grid_positions(n_cols: int, aisles: list[int], gap: float = SEAT_GAP) -> list[float]:
    """x of each column of a straight row, centred on 0 (same maths as layout.ts)."""
    xs, x = [], 0.0
    for c in range(n_cols):
        xs.append(x)
        x += gap + (gap * 0.6 if c in aisles else 0)
    mid = (xs[0] + xs[-1]) / 2 if xs else 0
    return [v - mid for v in xs]


def _row_sort_key(label: str):
    return (len(label), label)


def build_grid_layout(venue: Venue, seats: list[Seat]) -> dict:
    """Drawing for seats that have no positions yet (venues made before the editor):
    one straight block per section, rows in label order, like the old seat map.
    Sets x, y and layout_key on the seats."""
    by_section: dict[str, list[Seat]] = defaultdict(list)
    for s in seats:
        by_section[s.section].append(s)
    blocks, classes, y0 = [], [], 0.0
    for bi, (section, ss) in enumerate(sorted(by_section.items())):
        rows = sorted({s.row_label for s in ss}, key=_row_sort_key)
        n = max(s.seat_number for s in ss)
        aisles = _aisle_after(n)
        xs = grid_positions(n, aisles)
        common = Counter(s.seat_class for s in ss).most_common(1)[0][0]
        bid = f"b{bi + 1}"
        overrides: dict[str, dict] = {}
        present = set()
        for s in ss:
            r, c = rows.index(s.row_label), s.seat_number - 1
            present.add((r, c))
            s.x, s.y, s.rotation = xs[c], y0 + r * ROW_GAP, 0.0
            s.layout_key = f"{bid}:{r}:{c}"
            if s.seat_class != common:
                overrides[f"{r}:{c}"] = {"cls": s.seat_class}
        for r in range(len(rows)):
            for c in range(n):
                if (r, c) not in present:
                    overrides[f"{r}:{c}"] = {"removed": True}
        blocks.append({
            "id": bid, "x": 0, "y": y0, "rotation": 0, "rows": len(rows), "seatsPerRow": n,
            "seatGap": SEAT_GAP, "rowGap": ROW_GAP, "curve": 0, "aisles": aisles,
            "rowLabels": rows, "rowStart": rows[0] if rows else "A", "numberStart": 1, "numberDir": "ltr",
            "skipRemoved": False, "section": section, "seatClass": common, "overrides": overrides,
        })
        y0 += len(rows) * ROW_GAP + 48
    used: list[str] = []
    for name in sorted({s.seat_class for s in seats}, key=lambda n: (_norm(n) != "reguler", n)):
        color = _color_for(name, {}, used)
        used.append(color)
        classes.append({"name": name, "color": color})
    return {
        "version": 1,
        "stage": {"x": 0, "y": -96, "w": max(260.0, min(520.0, (max((s.x for s in seats), default=0) * 2) * 0.8)),
                  "h": 44, "label": "PANGGUNG", "shape": "arc"},
        "classes": classes, "blocks": blocks, "labels": [],
    }


def make_grid_seats(venue: Venue, section: str, rows: list[str], per_row: int, vip_rows: list[str]) -> None:
    """Seats for the simple "rows x seats" form (also used by the API and the seed)."""
    seats = [Seat(section=section, row_label=row, seat_number=n,
                  seat_class="VIP" if row in vip_rows else "REGULAR")
             for row in rows for n in range(1, per_row + 1)]
    venue.seats.extend(seats)
    venue.layout = build_grid_layout(venue, seats)


# ---------------------------------------------------------------- show classes

def _find_class(classes: list[ShowClass], name: str) -> ShowClass | None:
    return next((c for c in classes if c.name == name), None) or \
        next((c for c in classes if _norm(c.name) == _norm(name)), None)


def ensure_class(db: Session, show: Show, classes: list[ShowClass], name: str, price: Decimal | None,
                 colors: dict[str, str]) -> ShowClass:
    found = _find_class(classes, name)
    if found:
        return found
    if price is None:
        price = min((c.price for c in classes), default=None)
    if price is None:
        raise HTTPException(422, f"Harga untuk kelas {display_name(name)} belum diatur")
    c = ShowClass(show_id=show.id, name=name, price=price, sort_order=len(classes),
                  color=_color_for(name, colors, [x.color for x in classes]))
    db.add(c)
    classes.append(c)
    db.flush()
    return c


def create_show_inventory(db: Session, show: Show, venue: Venue, prices: dict[str, Decimal]) -> None:
    """Classes (from the venue's default classes) and one show_seat per seat."""
    colors = venue_colors(venue)
    classes: list[ShowClass] = []
    names = sorted({s.seat_class for s in venue.seats}, key=lambda n: list(colors).index(n) if n in colors else 99)
    for name in names:
        p = price_for(name, prices)
        if p is None:
            raise HTTPException(422, f"Harga untuk kelas {display_name(name)} belum diatur")
        ensure_class(db, show, classes, name, p, colors)
    for seat in venue.seats:
        c = _find_class(classes, seat.seat_class)
        db.add(ShowSeat(show_id=show.id, seat_id=seat.id, price=c.price, class_id=c.id))


def show_classes(db: Session, show_id) -> list[ShowClass]:
    return list(db.scalars(select(ShowClass).where(ShowClass.show_id == show_id)
                           .order_by(ShowClass.sort_order, ShowClass.name)))


def _backfill_show(db: Session, show: Show) -> None:
    seats = db.scalars(select(ShowSeat).where(ShowSeat.show_id == show.id, ShowSeat.class_id.is_(None))
                       .options(selectinload(ShowSeat.seat))).all()
    if not seats:
        return
    classes = show_classes(db, show.id)
    colors = venue_colors(show.venue)
    groups: dict[str, list[ShowSeat]] = defaultdict(list)
    for s in seats:
        groups[s.seat.seat_class].append(s)
    for name in sorted(groups, key=lambda n: (_norm(n) != "reguler", n)):
        xs = groups[name]
        c = ensure_class(db, show, classes, name, min(x.price for x in xs), colors)
        for x in xs:
            x.class_id = c.id


def backfill(db: Session) -> None:
    """Give data from before the editor what the editor needs. Only touches rows that
    are missing something, so it is cheap and safe to run on every start."""
    venue_ids = db.scalars(select(Seat.venue_id).where(Seat.x.is_(None)).distinct()).all()
    for vid in venue_ids:
        v = db.get(Venue, vid)
        seats = list(v.seats)
        if v.layout is None or all(s.x is None for s in seats):
            v.layout = build_grid_layout(v, seats)
        else:  # odd case: a few seats added by hand later; put them in a row of their own
            y = max((s.y for s in seats if s.y is not None), default=0) + ROW_GAP * 2
            loose = [s for s in seats if s.x is None]
            for i, (s, x) in enumerate(zip(loose, grid_positions(len(loose), []))):
                s.x, s.y, s.layout_key = x, y, s.layout_key or f"loose:{s.id}"
    show_ids = db.scalars(select(ShowSeat.show_id).where(ShowSeat.class_id.is_(None)).distinct()).all()
    for sid in show_ids:
        _backfill_show(db, db.get(Show, sid))
    seats = select(func.count()).where(OrderItem.order_id == Order.id).scalar_subquery()
    db.execute(update(Order).where(Order.seat_count.is_(None)).values(seat_count=seats),
               execution_options={"synchronize_session": False})
    db.commit()


# ---------------------------------------------------------------- saving a drawing

def locked_seat_ids(db: Session, venue_id) -> set:
    """Seats that may be moved but not removed or relabelled: in any order, or held/sold now."""
    seat_ids = select(Seat.id).where(Seat.venue_id == venue_id)
    in_orders = db.scalars(select(ShowSeat.seat_id).join(OrderItem, OrderItem.show_seat_id == ShowSeat.id)
                           .where(ShowSeat.seat_id.in_(seat_ids)).distinct()).all()
    taken = db.scalars(select(ShowSeat.seat_id).where(ShowSeat.seat_id.in_(seat_ids),
                                                      ShowSeat.status != SeatStatus.AVAILABLE).distinct()).all()
    return set(in_orders) | set(taken)


def _check_layout_doc(doc: dict) -> None:
    import json

    if len(json.dumps(doc)) > 1_500_000:
        raise HTTPException(413, "Denah terlalu besar")


def save_layout(db: Session, venue: Venue, doc: dict, seats_in: list, default_prices: dict[str, Decimal]) -> list[str]:
    """Replace the venue's seats with the drawn ones. Returns notes for the admin.
    Raises 409 if a seat that is in an order would be removed or relabelled."""
    _check_layout_doc(doc)
    if len(seats_in) > MAX_SEATS:
        raise HTTPException(422, f"Maksimal {MAX_SEATS} kursi per gedung")
    keys, labels = set(), set()
    for s in seats_in:
        lab = (s.section.strip(), s.row_label.strip(), s.seat_number)
        if s.key in keys:
            raise HTTPException(422, "Ada dua kursi dengan kunci yang sama di denah")
        if lab in labels:
            sec = f" ({lab[0]})" if lab[0] else ""
            raise HTTPException(422, f"Nomor kursi {lab[1]}{lab[2]}{sec} dipakai dua kali. Ubah huruf baris atau nomor awal salah satu blok.")
        keys.add(s.key)
        labels.add(lab)

    # One layout save at a time per venue; lock every show_seat of the venue so no
    # buyer can hold a seat while it is being removed (booking locks the same rows).
    db.execute(select(Venue.id).where(Venue.id == venue.id).with_for_update())
    db.scalars(select(ShowSeat.id).join(Seat, Seat.id == ShowSeat.seat_id)
               .where(Seat.venue_id == venue.id).order_by(ShowSeat.id).with_for_update()).all()

    existing = {s.layout_key: s for s in venue.seats if s.layout_key}
    loose = [s for s in venue.seats if not s.layout_key]
    locked = locked_seat_ids(db, venue.id)
    incoming = {s.key: s for s in seats_in}

    removed = [s for k, s in existing.items() if k not in incoming] + loose
    changed = [(existing[s.key], s) for s in seats_in if s.key in existing]
    relabelled = [(old, new) for old, new in changed
                  if (old.section, old.row_label, old.seat_number) != (new.section.strip(), new.row_label.strip(), new.seat_number)]

    bad = sorted(s.label for s in removed if s.id in locked)
    if bad:
        raise HTTPException(409, "Kursi ini sudah ada di pesanan, jadi tidak bisa dihapus (boleh digeser): "
                                 + ", ".join(bad[:20]) + (" …" if len(bad) > 20 else ""))
    bad = sorted(f"{old.label}→{new.row_label}{new.seat_number}" for old, new in relabelled if old.id in locked)
    if bad:
        raise HTTPException(409, "Nomor kursi yang sudah ada di pesanan tidak bisa diganti (tiketnya sudah tercetak): "
                                 + ", ".join(bad[:20]) + (" …" if len(bad) > 20 else ""))

    notes: list[str] = []
    if removed:
        ids = [s.id for s in removed]
        db.execute(delete(ShowSeat).where(ShowSeat.seat_id.in_(ids)))
        db.execute(delete(Seat).where(Seat.id.in_(ids)))
        db.flush()
        db.expire(venue, ["seats"])

    # Relabel in two steps so swapping two labels does not hit the UNIQUE constraint.
    for i, (old, _) in enumerate(relabelled):
        old.row_label = f"~{i}"
    db.flush()
    for old, new in changed:
        old.section, old.row_label, old.seat_number = new.section.strip(), new.row_label.strip(), new.seat_number
        old.seat_class, old.x, old.y, old.rotation = new.seat_class.strip(), new.x, new.y, new.rotation

    added = []
    for s in seats_in:
        if s.key not in existing:
            seat = Seat(venue_id=venue.id, layout_key=s.key, section=s.section.strip(), row_label=s.row_label.strip(),
                        seat_number=s.seat_number, seat_class=s.seat_class.strip(), x=s.x, y=s.y, rotation=s.rotation)
            db.add(seat)
            added.append(seat)
    venue.layout = doc
    db.flush()

    # Shows in this venue: new seats join every show. Shows that have no orders yet
    # follow the venue's classes again (so setting up before sales is easy); shows
    # with orders keep their own classes and the new seats go to the matching class.
    colors = venue_colors(venue)
    default_prices = show_default_prices(venue, default_prices)
    shows = db.scalars(select(Show).where(Show.venue_id == venue.id)).all()
    from ..models import Order  # local import: avoid a cycle in type checkers

    for sh in shows:
        classes = show_classes(db, sh.id)
        has_orders = db.scalar(select(func.count()).select_from(Order).where(Order.show_id == sh.id))
        before = {c.name for c in classes}
        if not has_orders:
            for ss in db.scalars(select(ShowSeat).where(ShowSeat.show_id == sh.id)
                                 .options(selectinload(ShowSeat.seat))).all():
                c = ensure_class(db, sh, classes, ss.seat.seat_class, price_for(ss.seat.seat_class, default_prices), colors)
                ss.class_id, ss.price = c.id, c.price
        for seat in added:
            c = ensure_class(db, sh, classes, seat.seat_class, price_for(seat.seat_class, default_prices), colors)
            db.add(ShowSeat(show_id=sh.id, seat_id=seat.id, price=c.price, class_id=c.id))
        db.flush()
        used = set(db.scalars(select(ShowSeat.class_id).where(ShowSeat.show_id == sh.id).distinct()))
        for c in list(classes):
            if c.id in used and c.name not in before:
                notes.append(f"Jadwal {sh.starts_at.astimezone(timezone.utc).strftime('%d-%m-%Y')}: kelas baru "
                             f"{display_name(c.name)} memakai harga Rp{int(c.price):,}".replace(",", ".") + ". Cek harganya.")
            if c.id not in used and not has_orders:  # drop classes nobody sits in any more
                db.delete(c)
    if added and shows:
        notes.insert(0, f"{len(added)} kursi baru ditambahkan ke {len(shows)} jadwal yang memakai gedung ini.")
    return notes

