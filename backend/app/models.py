"""Database tables. Mirrors the ERD in Bab III (diagram-bab3/src/02-erd.mmd).

Additions beyond the ERD, all for the thesis metrics or admin work:
- orders.extra_fields (answers to configurable extra form questions)
- orders status REFUND_REQUIRED (late payment whose seats were already resold)
- tickets.issued_at / notifications.sent_at + payments.settled_at give metric 1
- audit_logs and admin_time_entries give metric 2 (admin hours per production)
- site_settings: website content the admin edits in the CMS (hero picture, logo,
  default seat prices). Empty = fall back to the value in backend/.env
"""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _check(column: str, enum: type[StrEnum]) -> CheckConstraint:
    values = ", ".join(f"'{v.value}'" for v in enum)
    return CheckConstraint(f"{column} IN ({values})")


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


TS = DateTime(timezone=True)
MONEY = Numeric(12, 2)


class AdminRole(StrEnum):
    OWNER = "OWNER"
    STAFF = "STAFF"


class ShowStatus(StrEnum):
    DRAFT = "DRAFT"
    ON_SALE = "ON_SALE"
    CLOSED = "CLOSED"


class SeatStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    HELD = "HELD"
    BOOKED = "BOOKED"


class OrderStatus(StrEnum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    PAID = "PAID"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REFUND_REQUIRED = "REFUND_REQUIRED"


class PaymentStatus(StrEnum):
    PENDING = "PENDING"
    SETTLED = "SETTLED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"


class NotificationChannel(StrEnum):
    EMAIL = "EMAIL"
    WHATSAPP = "WHATSAPP"


class NotificationStatus(StrEnum):
    QUEUED = "QUEUED"
    SENT = "SENT"
    FAILED = "FAILED"


class AdminTaskCategory(StrEnum):
    """Components of metric 2: T_persiapan + ΣT_pesanan + T_pengecualian + T_rekap."""

    PREPARATION = "PREPARATION"
    ORDER_HANDLING = "ORDER_HANDLING"
    EXCEPTION = "EXCEPTION"
    RECAP = "RECAP"
    OTHER = "OTHER"


class AdminUser(Base):
    __tablename__ = "admin_users"
    __table_args__ = (_check("role", AdminRole),)
    id: Mapped[uuid.UUID] = pk()
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10), default=AdminRole.STAFF)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class Venue(Base):
    __tablename__ = "venues"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(Text)
    # The seat layout drawn in the admin editor (blocks of rows, curve, angle, stage,
    # text labels, class colours). The seats table holds the resulting seats; this is
    # only kept so the editor can open the drawing again. See services/layout.py.
    layout: Mapped[dict | None] = mapped_column(JSONB)
    seats: Mapped[list["Seat"]] = relationship(back_populates="venue")


class Seat(Base):
    __tablename__ = "seats"
    __table_args__ = (UniqueConstraint("venue_id", "section", "row_label", "seat_number"),)
    id: Mapped[uuid.UUID] = pk()
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"))
    section: Mapped[str] = mapped_column(String(40), default="Main")
    row_label: Mapped[str] = mapped_column(String(10))
    seat_number: Mapped[int] = mapped_column(Integer)
    # Default class for new shows (each show has its own classes, see ShowClass).
    seat_class: Mapped[str] = mapped_column(String(40), default="REGULAR")
    # Position on the drawn map (layout units, about 1 unit = 1 px at 100 %), and the
    # angle the seat faces. layout_key ties the seat to its place in the editor's
    # drawing ("block:row:col") so redrawing keeps the same seat ids.
    x: Mapped[float | None] = mapped_column(Float)
    y: Mapped[float | None] = mapped_column(Float)
    rotation: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    layout_key: Mapped[str | None] = mapped_column(String(60))
    venue: Mapped[Venue] = relationship(back_populates="seats")

    @property
    def short_label(self) -> str:
        return f"{self.row_label}{self.seat_number}"

    @property
    def section_name(self) -> str:
        """Section to show to people; "Main" is only the technical default."""
        return "" if self.section == "Main" else self.section

    @property
    def label(self) -> str:
        """What buyers and the door crew read. Includes the section ("Kiri A1"),
        because a hall with wings can have an A1 in every section."""
        return f"{self.section_name} {self.short_label}".strip()


class Event(Base):
    """A production (produksi)."""

    __tablename__ = "events"
    id: Mapped[uuid.UUID] = pk()
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    poster_url: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admin_users.id"))
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    shows: Mapped[list["Show"]] = relationship(back_populates="event")


class Show(Base):
    """One performance date (jadwal pentas) of an event."""

    __tablename__ = "shows"
    __table_args__ = (_check("status", ShowStatus),)
    id: Mapped[uuid.UUID] = pk()
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"))
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"))
    starts_at: Mapped[datetime] = mapped_column(TS)
    sales_open_at: Mapped[datetime | None] = mapped_column(TS)
    sales_close_at: Mapped[datetime | None] = mapped_column(TS)
    # When tickets can be scanned at the door, if the admin set it for this show. Empty =
    # the default around starts_at (CHECK_IN_* settings, see tickets.check_in_window).
    check_in_opens_at: Mapped[datetime | None] = mapped_column(TS)
    check_in_closes_at: Mapped[datetime | None] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(10), default=ShowStatus.DRAFT)
    event: Mapped[Event] = relationship(back_populates="shows")
    venue: Mapped[Venue] = relationship()


class ShowClass(Base):
    """A seat class of one show (e.g. "VIP", "Reguler", "Balkon"), with its own name,
    colour and price. Each show has its own list, so two shows in the same venue can
    use different classes and prices."""

    __tablename__ = "show_classes"
    __table_args__ = (UniqueConstraint("show_id", "name", name="uq_show_class_name"),)
    id: Mapped[uuid.UUID] = pk()
    show_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shows.id"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    price: Mapped[Decimal] = mapped_column(MONEY)
    color: Mapped[str] = mapped_column(String(7), default="#3f7a5c")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ShowSeat(Base):
    """Seat inventory per show. UNIQUE(show_id, seat_id) prevents double allocation."""

    __tablename__ = "show_seats"
    __table_args__ = (
        UniqueConstraint("show_id", "seat_id", name="uq_show_seat"),
        _check("status", SeatStatus),
        Index("ix_show_seats_hold", "status", "hold_expires_at"),
    )
    id: Mapped[uuid.UUID] = pk()
    show_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shows.id"), index=True)
    seat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("seats.id"))
    # Copy of the class price; this is what a buyer pays (copied into order_items at
    # hold time, so later price changes never touch existing orders).
    price: Mapped[Decimal] = mapped_column(MONEY)
    class_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("show_classes.id"))
    status: Mapped[str] = mapped_column(String(10), default=SeatStatus.AVAILABLE)
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id"))
    hold_expires_at: Mapped[datetime | None] = mapped_column(TS)
    seat: Mapped[Seat] = relationship()
    seat_class_ref: Mapped["ShowClass | None"] = relationship()

    @property
    def class_name(self) -> str:
        return self.seat_class_ref.name if self.seat_class_ref else self.seat.seat_class


class Buyer(Base):
    __tablename__ = "buyers"
    id: Mapped[uuid.UUID] = pk()
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), index=True)
    phone_wa: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (_check("status", OrderStatus), Index("ix_orders_pending", "status", "hold_expires_at"))
    id: Mapped[uuid.UUID] = pk()
    order_code: Mapped[str] = mapped_column(String(20), unique=True)
    buyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("buyers.id"))
    show_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shows.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default=OrderStatus.PENDING_PAYMENT)
    total_amount: Mapped[Decimal] = mapped_column(MONEY)
    # How many seats were ordered. Empty only for orders made by an older version of the
    # app; layout.backfill() fills those in at the next start.
    seat_count: Mapped[int | None] = mapped_column(Integer)
    extra_fields: Mapped[dict] = mapped_column(JSONB, default=dict)
    payment_url: Mapped[str | None] = mapped_column(String(500))
    hold_expires_at: Mapped[datetime] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    paid_at: Mapped[datetime | None] = mapped_column(TS)
    buyer: Mapped[Buyer] = relationship()
    show: Mapped[Show] = relationship()
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order")
    payments: Mapped[list["Payment"]] = relationship(back_populates="order")
    notifications: Mapped[list["Notification"]] = relationship(back_populates="order")


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[uuid.UUID] = pk()
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    show_seat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("show_seats.id"))
    price: Mapped[Decimal] = mapped_column(MONEY)
    order: Mapped[Order] = relationship(back_populates="items")
    show_seat: Mapped[ShowSeat] = relationship()
    ticket: Mapped["Ticket | None"] = relationship(back_populates="order_item")


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (_check("status", PaymentStatus),)
    id: Mapped[uuid.UUID] = pk()
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    gateway: Mapped[str] = mapped_column(String(30))
    gateway_ref: Mapped[str | None] = mapped_column(String(100), unique=True)
    method: Mapped[str | None] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(10), default=PaymentStatus.PENDING)
    raw_payload: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    settled_at: Mapped[datetime | None] = mapped_column(TS)
    order: Mapped[Order] = relationship(back_populates="payments")


class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[uuid.UUID] = pk()
    order_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("order_items.id"), unique=True)
    ticket_code: Mapped[str] = mapped_column(String(40), unique=True)
    qr_payload: Mapped[str] = mapped_column(Text)
    issued_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    # Attendance: when this ticket was scanned at the door. Empty = has not come.
    checked_in_at: Mapped[datetime | None] = mapped_column(TS)
    order_item: Mapped[OrderItem] = relationship(back_populates="ticket")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (_check("channel", NotificationChannel), _check("status", NotificationStatus))
    id: Mapped[uuid.UUID] = pk()
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    channel: Mapped[str] = mapped_column(String(10))
    recipient: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(10), default=NotificationStatus.QUEUED)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(TS)
    order: Mapped[Order] = relationship(back_populates="notifications")


class AuditLog(Base):
    """Timestamped log of system and admin actions (metric evidence, debugging)."""

    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(255))  # "system", "buyer", "gateway" or admin email
    action: Mapped[str] = mapped_column(String(60), index=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id"))
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("events.id"))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)


class AdminTimeEntry(Base):
    """Manual work the admin still does, logged in minutes per production (metric 2)."""

    __tablename__ = "admin_time_entries"
    __table_args__ = (_check("category", AdminTaskCategory),)
    id: Mapped[uuid.UUID] = pk()
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"), index=True)
    admin_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("admin_users.id"))
    category: Mapped[str] = mapped_column(String(20))
    minutes: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    worked_on: Mapped[datetime] = mapped_column(TS, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class SiteSetting(Base):
    """Key/value store for website content edited in the admin CMS. A missing key
    means "use the default from backend/.env" (see services/site.py)."""

    __tablename__ = "site_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict | list | str | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)


class UploadedFile(Base):
    """Pictures uploaded in the CMS when STORAGE_BACKEND=database (see storage.py)."""

    __tablename__ = "uploaded_files"
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    content_type: Mapped[str] = mapped_column(String(40))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
