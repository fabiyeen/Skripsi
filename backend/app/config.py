"""All business settings live here so they can change after the stakeholder interview
without touching code. Every value can be overridden with an environment variable
(same name, upper case) or in backend/.env. See .env.example."""

from decimal import Decimal
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ExtraField(BaseSettings):
    """An extra question on the buyer form, e.g. 'Asal kampus'."""

    key: str
    label: str
    required: bool = False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- infrastructure ---
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/tiket"
    frontend_url: str = "http://localhost:3000"
    backend_url: str = "http://localhost:8000"
    cors_origins: list[str] = ["http://localhost:3000"]

    # --- business rules (UNCONFIRMED, revisit after interview) ---
    theater_name: str = "Teater Rintisan"
    hold_minutes: int = 10
    max_seats_per_order: int = 6
    # Default price per seat class for new shows. Only the starting value: once the admin
    # saves default prices in the CMS (Konten > Tampilan situs), those win.
    seat_prices: dict[str, Decimal] = {"REGULAR": Decimal("50000"), "VIP": Decimal("100000")}
    currency: str = "IDR"
    buyer_phone_required: bool = True
    # Extra questions on the buyer form. JSON in env, e.g.
    # FORM_EXTRA_FIELDS='[{"key":"source","label":"Tahu dari mana?","required":false}]'
    form_extra_fields: list[ExtraField] = []
    # If a payment arrives after the hold expired: rebook if the seats are still free.
    rebook_late_payments: bool = True
    expire_sweep_seconds: int = 30

    # --- branding (shown on the website and in the e-ticket email) ---
    theater_tagline: str = "Komunitas seni pertunjukan"
    # Full URL or a path under frontend/public, e.g. /brand/logo.png. Empty = text placeholder.
    theater_logo_url: str = ""
    contact_whatsapp: str = ""  # international format without +, e.g. 6281234567890
    contact_instagram: str = ""  # handle without @
    contact_email: str = ""

    # --- uploaded pictures (posters, hero, logo) ---
    # "local" = save in upload_dir, served by the backend at /uploads/. See app/storage.py
    # for how to add cloud storage when deploying.
    storage_backend: str = "local"
    upload_dir: str = "uploads"
    upload_max_mb: int = 8

    # --- payment gateway ---
    # "mock" = built-in fake payment page for demos/tests; "midtrans" = Midtrans.
    payment_gateway: str = "mock"
    midtrans_server_key: str = ""  # sandbox keys start with SB-Mid-server-
    # Checks the signature_key on webhooks and status answers. Midtrans accounts made
    # since 28 Oct 2026 have a separate "Signature Secret Key"; empty = use the server key
    # (older accounts, where both are the same).
    midtrans_signature_key: str = ""
    midtrans_is_production: bool = False
    # "qris" = QR code on our own order page (Core API); "snap" = Midtrans hosted page.
    midtrans_payment: str = "qris"
    # How often the server asks the gateway about unpaid orders (fallback for the
    # webhook, which cannot reach localhost). 0 = never.
    payment_poll_seconds: int = 5

    # --- e-ticket delivery ---
    # "console" = write .eml files to email_outbox_dir; "smtp" = send for real.
    email_backend: str = "console"
    email_outbox_dir: str = "outbox"
    email_from: str = "tiket@example.com"
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True

    # --- admin auth ---
    jwt_secret: str = "dev-only-secret-change-me-in-production-please"
    jwt_expire_hours: int = 12
    ticket_secret: str = "change-me-too"
    # Created on first start if no admin exists.
    bootstrap_admin_email: str = "admin@example.com"
    bootstrap_admin_password: str = "admin123"

    run_background_jobs: bool = Field(True, description="Disable in tests")

    @field_validator("midtrans_server_key", "midtrans_signature_key")
    @classmethod
    def _strip_key(cls, v: str) -> str:
        # Copy-paste often brings spaces or quotes along; Midtrans then answers 401.
        return v.strip().strip('"').strip("'").strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
