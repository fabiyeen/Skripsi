# What to change after the stakeholder interview

Everything the interview might change was kept in configuration or in one place in
the code. Most items are a line in `backend/.env`.

| Question for the interview | Current assumption | Where to change it |
|---|---|---|
| How long should a seat be held while paying? | 10 minutes | `HOLD_MINUTES` |
| Ticket prices and seat classes | REGULAR 50,000, VIP 100,000 | Admin > Konten (per schedule, and defaults for new ones). `SEAT_PRICES` is only the starting default |
| Max tickets per buyer | 6 | `MAX_SEATS_PER_ORDER` |
| What buyer data do they need? | name, email, WhatsApp | `BUYER_PHONE_REQUIRED`, `FORM_EXTRA_FIELDS` (extra questions appear on the form, in the dashboard and in the CSV automatically) |
| Venue layout | 8 rows x 12 seats, rows A-B VIP (demo) | `POST /api/admin/venues`, or edit `app/seed.py`. Irregular layouts: add rows to the `seats` table |
| Which payment gateway? | Midtrans Snap (sandbox), mock for demos | `PAYMENT_GATEWAY`, `MIDTRANS_SERVER_KEY`. Another gateway: add a file next to `app/payments/midtrans.py` with the same two methods |
| Which payment methods? | whatever the gateway enables (QRIS, VA, e-wallet) | gateway dashboard |
| Email sender | console (`.eml` files) | `EMAIL_BACKEND=smtp` + `SMTP_*` |
| WhatsApp e-ticket | not yet | add a channel in `app/services/tickets.py::deliver_order` (the `notifications` table already has `WHATSAPP`) |
| Late payment after hold expired | rebook if seat free, else refund by admin | `REBOOK_LATE_PAYMENTS` |
| Refund policy | admin cancels the order, refund done manually | `POST /api/admin/orders/{id}/cancel` |
| Theater name on e-ticket | "Teater Rintisan" | `THEATER_NAME` |
| Baseline for metric 2 (hours per production today) | from interview | record in the thesis; compare with dashboard totals |

## Not built yet (good next steps)

- Admin forms for creating productions, venues and shows (the API exists, see `/docs`).
- WhatsApp delivery (provider not chosen).
- Camera QR scanning at the door (check-in page accepts pasted or scanner input).
- Database migrations with Alembic (tables are created on startup for now).
- Deployment config.
