"""Website content the admin edits in the CMS, stored in site_settings.

Every value falls back to backend/.env when the admin has not set it, so a fresh
install looks the same as before and the .env file stays the "factory default"."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import SiteSetting

# key -> description (also the list of keys the admin may change)
KEYS = {
    "hero_image_url": "Background picture of the landing page hero",
    "theater_logo_url": "Logo (overrides THEATER_LOGO_URL)",
    "theater_tagline": "Tagline (overrides THEATER_TAGLINE)",
    "default_seat_prices": "Price per seat class for new shows (overrides SEAT_PRICES)",
}


def _raw(db: Session) -> dict:
    return {r.key: r.value for r in db.scalars(select(SiteSetting))}


def site_content(db: Session, s: Settings) -> dict:
    """Effective values: admin's value if set, else the .env default."""
    raw = _raw(db)
    prices = raw.get("default_seat_prices") or {}
    return {
        "hero_image_url": raw.get("hero_image_url") or "",
        "theater_logo_url": raw.get("theater_logo_url") or s.theater_logo_url,
        "theater_tagline": raw.get("theater_tagline") or s.theater_tagline,
        "default_seat_prices": {k: Decimal(str(v)) for k, v in prices.items()} or dict(s.seat_prices),
    }


def default_prices(db: Session, s: Settings) -> dict[str, Decimal]:
    return site_content(db, s)["default_seat_prices"]


def set_values(db: Session, values: dict) -> None:
    """Set keys; None or "" deletes the key (back to the .env default). Caller commits."""
    for key, value in values.items():
        if key not in KEYS:
            continue
        row = db.get(SiteSetting, key)
        if value in (None, "", {}):
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(SiteSetting(key=key, value=value))
        else:
            row.value = value
