"""Demo data: one venue (rows A-H x 12 seats, A-B VIP), one production, two shows on sale.
Run: python -m app.seed"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .db import SessionLocal
from .services.site import default_prices
from .models import AdminUser, Event, Show, ShowStatus, Venue
from .services.layout import create_show_inventory, make_grid_seats


def fill_demo_data(db: Session, s: Settings) -> bool:
    """Add the demo data unless the database already has a venue. Returns True if added."""
    if db.scalar(select(Venue).limit(1)):
        return False
    admin = db.scalar(select(AdminUser).limit(1))
    venue = Venue(name="Gedung Pertunjukan Contoh", address="Jl. Contoh No. 1, Gading Serpong")
    db.add(venue)
    make_grid_seats(venue, "Main", list("ABCDEFGH"), 12, ["A", "B"])
    event = Event(title="Rumah di Ujung Senja",
                  description=("Lakon contoh untuk demo sistem. Sebuah keluarga berkumpul untuk terakhir kalinya "
                               "di rumah tua mereka sebelum dijual, dan setiap ruangan menyimpan rahasia. "
                               "Ganti judul, sinopsis dan jadwal ini dengan produksi yang sebenarnya."),
                  created_by=admin.id if admin else None)
    db.add(event)
    db.flush()
    prices = default_prices(db, s)
    base = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=14)
    for d in (0, 1):
        show = Show(event=event, venue=venue, starts_at=base + timedelta(days=d), status=ShowStatus.ON_SALE)
        db.add(show)
        db.flush()
        create_show_inventory(db, show, venue, prices)
    db.commit()
    return True


def main() -> None:
    from .main import init_db  # main imports this file too

    init_db()
    s = get_settings()
    with SessionLocal() as db:
        if fill_demo_data(db, s):
            print(f"Seeded venue, event and 2 shows. Admin login: {s.bootstrap_admin_email} / (BOOTSTRAP_ADMIN_PASSWORD)")
        else:
            print("Data already exists, skipping seed.")


if __name__ == "__main__":
    main()
