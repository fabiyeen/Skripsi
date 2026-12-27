import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, EmailStr, Field

# A seat price set by the admin (rupiah). Must be > 0: gateways reject free orders.
Price = Annotated[Decimal, Field(gt=0, le=100_000_000, decimal_places=2)]


# No control characters (newlines, tabs...): names end up in email headers and CSVs.
NO_CONTROL = r"^[^\x00-\x1f\x7f]*$"


class BuyerIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120, pattern=NO_CONTROL)
    email: EmailStr
    phone_wa: str | None = Field(None, max_length=30, pattern=r"^[0-9+\-\s]*$")


class OrderCreate(BaseModel):
    show_id: uuid.UUID
    show_seat_ids: list[uuid.UUID] = Field(max_length=50)
    buyer: BuyerIn
    # Answers to the extra form questions; keys are checked against FORM_EXTRA_FIELDS.
    extra_fields: dict[Annotated[str, Field(max_length=50)], Annotated[str, Field(max_length=500)]] = \
        Field(default={}, max_length=20)


class OrderCreated(BaseModel):
    order_code: str
    payment_url: str | None
    hold_expires_at: datetime
    total_amount: Decimal


class SeatOut(BaseModel):
    id: uuid.UUID
    label: str
    section: str
    row_label: str
    seat_number: int
    seat_class: str
    price: Decimal
    status: str
    # position on the drawn map (see services/layout.py) and the seat's class colour
    x: float = 0
    y: float = 0
    rotation: float = 0
    class_id: uuid.UUID | None = None
    class_color: str | None = None


class AdminSeatOut(SeatOut):
    order_code: str | None = None
    buyer_name: str | None = None
    buyer_email: str | None = None
    buyer_phone: str | None = None
    checked_in: bool = False


class ShowSummary(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    event_title: str
    event_description: str | None
    poster_url: str | None
    venue_name: str
    starts_at: datetime
    status: str
    min_price: Decimal | None
    available: int
    held: int
    booked: int


class ShowDetail(ShowSummary):
    seats: list[SeatOut]
    # stage and text labels of the venue drawing (seats carry their own positions)
    layout: dict | None = None


class QrisOut(BaseModel):
    image_path: str
    gateway_image_url: str | None


class OrderOut(BaseModel):
    order_code: str
    status: str
    total_amount: Decimal
    hold_expires_at: datetime
    created_at: datetime
    paid_at: datetime | None
    payment_url: str | None
    seats: list[str]
    show: ShowSummary
    buyer_name: str
    # QRIS only, while unpaid. image_path = our PNG of the QR; gateway_image_url =
    # Midtrans' own picture (paste that URL into the sandbox QRIS simulator).
    qris: QrisOut | None = None
    # paid orders only: SENDING | SENT | FAILED (e-ticket email)
    ticket_status: str | None = None


class AdminOrderOut(BaseModel):
    id: uuid.UUID
    order_code: str
    status: str
    total_amount: Decimal
    seats: list[str]
    seat_count: int
    checked_in_count: int  # tickets of this order scanned at the door
    check_in_closed: bool  # the show's scan window is over: who is missing did not come
    buyer_name: str
    buyer_email: str
    buyer_phone: str | None
    extra_fields: dict
    created_at: datetime
    paid_at: datetime | None
    ticket_sent_at: datetime | None
    payment_method: str | None
    ticket_status: str | None = None


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class VenueCreate(BaseModel):
    name: str
    address: str | None = None
    rows: list[str] = Field(min_length=1, examples=[["A", "B", "C"]])
    seats_per_row: int = Field(ge=1, le=100)
    section: str = "Main"
    vip_rows: list[str] = []


class LayoutSeatIn(BaseModel):
    """One seat of a drawn venue, as computed by the editor (frontend/lib/layout.ts)."""

    key: str = Field(min_length=1, max_length=60)
    section: str = Field("", max_length=40, pattern=NO_CONTROL)
    row_label: str = Field(min_length=1, max_length=10, pattern=NO_CONTROL)
    seat_number: int = Field(ge=0, le=9999)
    seat_class: str = Field(min_length=1, max_length=40, pattern=NO_CONTROL)
    x: float = Field(ge=-100_000, le=100_000)
    y: float = Field(ge=-100_000, le=100_000)
    rotation: float = Field(0, ge=-360, le=360)


class VenueLayoutIn(BaseModel):
    """Create or redraw a venue: the drawing (kept for the editor) + its seats."""

    name: str = Field(min_length=1, max_length=120, pattern=NO_CONTROL)
    address: str | None = Field(None, max_length=500)
    layout: dict
    seats: list[LayoutSeatIn] = Field(min_length=1, max_length=5000)


class EventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)  # the synopsis
    poster_url: str | None = Field(None, max_length=500)


class EventUpdate(BaseModel):
    """Only the fields sent are changed. poster_url "" or null removes the poster."""

    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    poster_url: str | None = Field(None, max_length=500)


class ShowCreate(BaseModel):
    event_id: uuid.UUID
    venue_id: uuid.UUID
    starts_at: datetime
    sales_open_at: datetime | None = None
    sales_close_at: datetime | None = None
    # Price per seat class; defaults to the CMS default prices (or SEAT_PRICES in .env).
    prices: dict[str, Price] | None = None


class ShowUpdate(BaseModel):
    """Only the fields sent are changed. The venue cannot change (seats already exist)."""

    starts_at: AwareDatetime | None = None
    sales_open_at: AwareDatetime | None = None
    sales_close_at: AwareDatetime | None = None
    # When tickets can be scanned; null = the default window around starts_at.
    check_in_opens_at: AwareDatetime | None = None
    check_in_closes_at: AwareDatetime | None = None


class PricesIn(BaseModel):
    prices: dict[str, Price]


class ClassPrice(BaseModel):
    seat_class: str
    price: Decimal
    seats: int
    sold_or_held: int
    id: uuid.UUID | None = None
    color: str | None = None


class ShowClassIn(BaseModel):
    """id = an existing class of this show; key = how `assign` refers to this class
    (the id for existing classes, any temporary text for a new one)."""

    id: uuid.UUID | None = None
    key: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=40, pattern=NO_CONTROL)
    color: str = Field("#3f7a5c", pattern=r"^#[0-9a-fA-F]{6}$")
    price: Price


class ShowClassesIn(BaseModel):
    """All classes of a show (classes left out are deleted; they must be empty) and
    seats that move to another class: {show_seat_id: class key}."""

    classes: list[ShowClassIn] = Field(min_length=1, max_length=30)
    assign: dict[uuid.UUID, str] = Field(default={}, max_length=5000)


class AdminShowDetail(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    venue_id: uuid.UUID
    venue_name: str
    starts_at: datetime
    sales_open_at: datetime | None
    sales_close_at: datetime | None
    # the times that apply now, and whether the admin set them (else: the default)
    check_in_opens_at: datetime
    check_in_closes_at: datetime
    check_in_custom: bool
    status: str
    order_count: int
    prices: list[ClassPrice]


class SiteIn(BaseModel):
    """Only the fields sent are changed; "" or null = back to the .env default."""

    hero_image_url: str | None = Field(None, max_length=500)
    theater_logo_url: str | None = Field(None, max_length=500)
    theater_tagline: str | None = Field(None, max_length=200)
    default_seat_prices: dict[str, Price] | None = None


class ShowStatusIn(BaseModel):
    status: str


class CancelIn(BaseModel):
    reason: str = ""


class CheckInIn(BaseModel):
    payload: str


class TimeEntryIn(BaseModel):
    event_id: uuid.UUID
    category: str
    minutes: int = Field(ge=1, le=24 * 60)
    note: str | None = None
    worked_on: datetime | None = None


class TimeEntryOut(TimeEntryIn):
    id: uuid.UUID
    admin_email: str
    created_at: datetime
