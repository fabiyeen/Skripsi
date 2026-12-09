"""Demo data: one venue (rows A-H x 12 seats, A-B VIP), one production, two shows on sale.
Run: python -m app.seed"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .config import get_settings
from .db import SessionLocal
from .main import init_db
from .services.site import default_prices
from .models import AdminUser, Event, Seat, Show, ShowSeat, ShowStatus, Venue


def main() -> None:
    init_db()
    s = get_settings()
    with SessionLocal() as db:
        if db.scalar(select(Venue).limit(1)):
            print("Data already exists, skipping seed.")
            return
        admin = db.scalar(select(AdminUser).limit(1))
        venue = Venue(name="Gedung Pertunjukan Contoh", address="Jl. Contoh No. 1, Gading Serpong")
        db.add(venue)
        for row in "ABCDEFGH":
            for n in range(1, 13):
                db.add(Seat(venue=venue, row_label=row, seat_number=n,
                            seat_class="VIP" if row in "AB" else "REGULAR"))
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
            for seat in venue.seats:
                db.add(ShowSeat(show_id=show.id, seat_id=seat.id, price=prices[seat.seat_class]))
        db.commit()
        print(f"Seeded venue, event and 2 shows. Admin login: {s.bootstrap_admin_email} / (BOOTSTRAP_ADMIN_PASSWORD)")


if __name__ == "__main__":
    main()
