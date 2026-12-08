from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import SeatStatus, Show, ShowSeat
from ..schemas import SeatOut, ShowSummary


def effective_status(s: ShowSeat, t: datetime | None = None) -> str:
    t = t or datetime.now(timezone.utc)
    if s.status == SeatStatus.HELD and s.hold_expires_at and s.hold_expires_at <= t:
        return SeatStatus.AVAILABLE
    return s.status


def load_seats(db: Session, show_id) -> list[ShowSeat]:
    seats = db.scalars(select(ShowSeat).where(ShowSeat.show_id == show_id)
                       .options(selectinload(ShowSeat.seat))).all()
    return sorted(seats, key=lambda s: (s.seat.section, s.seat.row_label, s.seat.seat_number))


def seat_out(s: ShowSeat) -> SeatOut:
    return SeatOut(id=s.id, label=s.seat.label, section=s.seat.section, row_label=s.seat.row_label,
                   seat_number=s.seat.seat_number, seat_class=s.seat.seat_class, price=s.price,
                   status=effective_status(s))


def show_summary(show: Show, seats: list[ShowSeat]) -> ShowSummary:
    counts = Counter(effective_status(s) for s in seats)
    avail_prices = [s.price for s in seats]
    return ShowSummary(
        id=show.id, event_id=show.event_id, event_title=show.event.title,
        event_description=show.event.description, poster_url=show.event.poster_url,
        venue_name=show.venue.name, starts_at=show.starts_at, status=show.status,
        min_price=min(avail_prices) if avail_prices else None,
        available=counts[SeatStatus.AVAILABLE], held=counts[SeatStatus.HELD], booked=counts[SeatStatus.BOOKED],
    )
