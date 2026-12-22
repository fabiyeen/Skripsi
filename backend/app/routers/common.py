from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import NotificationStatus, Order, OrderStatus, SeatStatus, Show, ShowSeat
from ..schemas import SeatOut, ShowSummary


def effective_status(s: ShowSeat, t: datetime | None = None) -> str:
    t = t or datetime.now(timezone.utc)
    if s.status == SeatStatus.HELD and s.hold_expires_at and s.hold_expires_at <= t:
        return SeatStatus.AVAILABLE
    return s.status


def order_seats(o: Order) -> list[str]:
    """Seat labels of an order in the order people read them: A2, A10, B1."""
    seats = sorted((i.show_seat.seat for i in o.items),
                   key=lambda s: (s.section, len(s.row_label), s.row_label, s.seat_number))
    return [s.label for s in seats]


def ticket_status(o: Order) -> str | None:
    """SENT | FAILED | SENDING for a paid order, None otherwise. SENT wins: once an
    e-ticket arrived, a later failed resend does not take it away."""
    if o.status != OrderStatus.PAID:
        return None
    if any(n.status == NotificationStatus.SENT for n in o.notifications):
        return "SENT"
    latest = max(o.notifications, key=lambda n: n.created_at, default=None)
    return "FAILED" if latest and latest.status == NotificationStatus.FAILED else "SENDING"


def load_seats(db: Session, show_id) -> list[ShowSeat]:
    seats = db.scalars(select(ShowSeat).where(ShowSeat.show_id == show_id)
                       .options(selectinload(ShowSeat.seat), selectinload(ShowSeat.seat_class_ref))).all()
    return sorted(seats, key=lambda s: (s.seat.section, s.seat.row_label, s.seat.seat_number))


def seat_out(s: ShowSeat) -> SeatOut:
    return SeatOut(id=s.id, label=s.seat.label, section=s.seat.section, row_label=s.seat.row_label,
                   seat_number=s.seat.seat_number, seat_class=s.class_name, price=s.price,
                   status=effective_status(s), x=s.seat.x or 0, y=s.seat.y or 0, rotation=s.seat.rotation or 0,
                   class_id=s.class_id, class_color=s.seat_class_ref.color if s.seat_class_ref else None)


def public_layout(show: Show) -> dict | None:
    """Stage and text labels of the venue drawing, for the buyer's seat map."""
    doc = show.venue.layout or {}
    return {"stage": doc.get("stage"), "labels": doc.get("labels") or []} if doc else None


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
