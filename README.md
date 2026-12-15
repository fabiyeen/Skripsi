# Sistem Tiket Teater Berbasis Web

Thesis project (Skripsi, Teknik Komputer): online seat selection, temporary seat hold,
automatic payment verification through a payment gateway, and e-tickets by email for a
new theater organization that currently sells tickets with Google Forms + Excel.

The design follows the Bab III diagrams (architecture, ERD, booking flowchart, payment
sequence, seat states).

| Part | Stack | Folder |
|---|---|---|
| REST API, hold logic, webhook, e-ticket | FastAPI, SQLAlchemy 2, Pydantic | `backend/` |
| Buyer pages and admin dashboard | Next.js (App Router, TypeScript) | `frontend/` |
| Database | PostgreSQL 16 | `docker-compose.yml` |

## Run locally

New to this? Follow the step-by-step guide for Windows, macOS and Linux:
[docs/run-it-yourself.md](docs/run-it-yourself.md).

```bash
# 1. database
docker compose up -d

# 2. backend  (http://localhost:8000, API docs at /docs)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m app.seed            # demo venue, production and 2 shows
uvicorn app.main:app --reload

# 3. frontend  (http://localhost:3000)
cd frontend
cp .env.example .env.local
npm install && npm run dev
```

Admin dashboard: http://localhost:3000/admin, login `admin@example.com` / `admin123`
(set `BOOTSTRAP_ADMIN_*` in `.env` before the first start).

By default the payment gateway is a **mock**: after choosing seats you land on a fake
payment page with "pay" and "fail" buttons, which sends a signed webhook to the backend
just like a real gateway. E-tickets are written as `.eml` files to `backend/outbox/`
(open them in any mail app). Switch to Midtrans sandbox and real SMTP in `.env`.

## Tests

```bash
cd backend
createdb -h localhost -U postgres tiket_test   # once (or: docker compose exec db createdb -U postgres tiket_test)
pytest
```

Covers the full flow, double booking (30 concurrent buyers for one seat, exactly one
wins), hold expiry, late payments, failed payment and retry, webhook signature and
idempotency, admin dashboard, check-in, and the metric calculations.

## Performance benchmark (thesis Bab IV)

`backend/bench/` load-tests metric 1 (payment confirmed to e-ticket sent) at 1-50
concurrent buyers and re-checks double booking under up to 200 simultaneous buyers.
Method, how to run and the 8 Dec 2026 results: [backend/bench/README.md](backend/bench/README.md).

## How the booking works

1. `POST /api/orders`: one database transaction locks the chosen `show_seats` rows
   (`SELECT ... FOR UPDATE`, in id order to avoid deadlocks). If any seat is not
   `AVAILABLE` it returns `409` and nothing is held. Otherwise seats become `HELD`,
   an order `PENDING_PAYMENT` is created with `hold_expires_at = now + HOLD_MINUTES`.
   `UNIQUE(show_id, seat_id)` on `show_seats` is the second safety net.
2. The backend creates a payment at the gateway and redirects the buyer there.
3. The gateway calls `POST /api/payments/notification`. The signature is verified, the
   handler is idempotent, and in one transaction seats go `HELD -> BOOKED` and the order
   `PAID`. A failed payment can be retried while the hold lasts.
4. A background task issues one QR ticket per seat and emails it.
5. A sweep every `EXPIRE_SWEEP_SECONDS` expires unpaid orders and frees their seats.
   An expired hold is also released on the spot if another buyer picks that seat.
6. Payment arriving after expiry: rebooked if the seats are still free, otherwise the
   order becomes `REFUND_REQUIRED` for the admin.

## Thesis metrics

Both are visible on the admin dashboard and at `GET /api/admin/metrics?event_id=...`.

- **Metric 1, order processing time**: `notifications.sent_at - payments.settled_at`
  per paid order (payment confirmed to e-ticket sent). Reports mean, P50, P95, max and
  share under 5 s. Every API response also carries an `X-Process-Time-Ms` header.
- **Metric 2, admin hours per production**: admins log the manual work that remains
  (preparation, order handling, exceptions, recap) in minutes on the dashboard. Totals
  per category per production, next to the number of orders that needed no admin action.
  `audit_logs` keeps a timestamped trail of every system and admin action.

## After the stakeholder interview

See [docs/after-interview.md](docs/after-interview.md) for the list of assumptions and
exactly where each one is changed.

## Security and deploying

See [docs/security.md](docs/security.md) for the security review, what each protection
does, and the checklist of settings to change before deploying. In production
(`APP_ENV=production`) the backend refuses to start with the default secrets.
