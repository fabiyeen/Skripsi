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
    # "development" (laptop) or "production" (deployed). In production the server
    # refuses to start with the default secrets/passwords or the mock gateway; see
    # production_problems() below and docs/security.md. A FRONTEND_URL that starts with
    # https:// also counts as production, so a forgotten APP_ENV cannot slip through.
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/tiket"
    frontend_url: str = "http://localhost:3000"
    backend_url: str = "http://localhost:8000"
    cors_origins: list[str] = ["http://localhost:3000"]

    # True on hosts that pause the process between requests (Vercel). E-tickets are then
    # sent before the webhook is answered instead of after, because work left for "after
    # the response" may never run there. See docs/deploy-vercel.md.
    serverless: bool = False
    # Fill an empty database with the demo venue, production and two shows at start-up.
    seed_demo_data: bool = False

    # --- business rules (UNCONFIRMED, revisit after interview) ---
    theater_name: str = "Teater Rintisan"
    hold_minutes: int = 10
    max_seats_per_order: int = 10
    # A ticket's QR can be scanned from this long before its show starts, for this long
    # (so 60 and 180 = from 1 hour before the start until 2 hours after it). Only the
    # default: the admin can set other times per show in Konten.
    check_in_opens_minutes_before: int = 60
    check_in_window_minutes: int = 180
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
    # "local" = save in upload_dir; "database" = keep them in PostgreSQL, for hosts without
    # a permanent disk (Vercel). Both are served by the backend at /uploads/. See app/storage.py.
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

    # Only for a deployed DEMO with fake payments: allows PAYMENT_GATEWAY=mock in
    # production. Anyone can then "pay" with the mock page, so never for real sales.
    allow_mock_gateway_in_production: bool = False

    # --- abuse limits (per visitor IP, kept in memory; 0 = no limit) ---
    rate_limit_enabled: bool = True
    # New orders (seat holds) per IP per 10 minutes. Stops one script from holding
    # every seat. Not lower: many phones on one mobile network (CGNAT) or one wifi
    # share an IP, so a strict limit would block real buyers on a busy sales day.
    orders_per_ip_per_10min: int = 40
    # Unpaid orders with a running hold per buyer email.
    max_active_orders_per_email: int = 3
    # Order page reads/payment checks per IP per minute (one open order page polls 20/min).
    order_reads_per_ip_per_min: int = 300
    # Admin login attempts per IP per 15 minutes (password guessing).
    logins_per_ip_per_15min: int = 10
    # Behind a hosting proxy (Render, Railway, Fly...) every request comes from the
    # proxy's IP. Set to 1 there so the real visitor IP is read from X-Forwarded-For.
    # Leave 0 on a laptop, otherwise visitors could fake their IP.
    trusted_proxy_hops: int = 0

    run_background_jobs: bool = Field(True, description="Disable in tests")

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Hosts such as Neon give postgres:// or postgresql://; SQLAlchemy needs the driver name.
        v = v.strip()
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @field_validator("midtrans_server_key", "midtrans_signature_key")
    @classmethod
    def _strip_key(cls, v: str) -> str:
        # Copy-paste often brings spaces or quotes along; Midtrans then answers 401.
        return v.strip().strip('"').strip("'").strip()


DEFAULT_SECRETS = {"dev-only-secret-change-me-in-production-please", "change-me-too", "", "secret",
                   "changeme", "change-me"}
WEAK_PASSWORDS = {"admin123", "admin", "password", "12345678", "123456", "admin1234", "akshaya"}


def is_production(s: "Settings") -> bool:
    return s.app_env.lower() in ("production", "prod") or s.frontend_url.startswith("https://")


def production_problems(s: "Settings") -> list[str]:
    """Settings that are fine on a laptop but dangerous on a public server. The repo is
    public, so every default value in this file is known to everyone."""
    problems = []
    if s.jwt_secret in DEFAULT_SECRETS or len(s.jwt_secret) < 32:
        problems.append("JWT_SECRET is the default or shorter than 32 characters (anyone could log in as admin)")
    if s.ticket_secret in DEFAULT_SECRETS or len(s.ticket_secret) < 32:
        problems.append("TICKET_SECRET is the default or shorter than 32 characters (anyone could forge ticket QR codes)")
    if s.ticket_secret == s.jwt_secret:
        problems.append("TICKET_SECRET must differ from JWT_SECRET")
    if s.bootstrap_admin_password.lower() in WEAK_PASSWORDS or len(s.bootstrap_admin_password) < 10:
        problems.append("BOOTSTRAP_ADMIN_PASSWORD is a known/weak password (use 10+ characters)")
    if s.payment_gateway == "mock" and not s.allow_mock_gateway_in_production:
        problems.append("PAYMENT_GATEWAY=mock lets anyone mark an order as paid (use midtrans, or set "
                        "ALLOW_MOCK_GATEWAY_IN_PRODUCTION=true for a fake-payment demo only)")
    if "*" in s.cors_origins:
        problems.append('CORS_ORIGINS must list the frontend address, not "*"')
    return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
