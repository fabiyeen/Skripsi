# Security review (15 December 2026)

A review of the whole backend before the stakeholder demo and the first deployment.
Scope: Midtrans QRIS webhook and polling, admin login, CMS picture uploads, seat holds
and orders, secrets, CORS, input checks. Payments are Midtrans **sandbox** only.

## What was already good

- **Payment webhook** (`/api/payments/notification`): every Midtrans message is checked
  with its SHA-512 `signature_key`, the paid amount must equal the order total, and the
  same message twice does nothing (idempotent). Status polling goes through the very
  same check, so a fake "paid" message is rejected either way.
- **Prices come from the server.** The browser only sends seat IDs; the total is
  computed in the database, so a buyer cannot change the price.
- **No double booking.** Seats are locked (`SELECT ... FOR UPDATE`) while they are held.
- **Passwords** are stored as scrypt hashes; admin endpoints all require a login token.
- **Picture uploads** are opened with Pillow, must be JPG/PNG/WEBP, are re-encoded
  (strips hidden content and GPS data) and saved under a random name. Uploading a
  script or an HTML/SVG file is not possible.
- **Ticket QR codes** are signed (HMAC), so a made-up QR is refused at the door.
- **Secrets** live only in `backend/.env`, which is in `.gitignore`.

## What was fixed in this change

| # | Risk | Plain-language explanation | Fix |
|---|------|---------------------------|-----|
| 1 | **High** (on deploy) | The repo is public, so the default `JWT_SECRET`, `TICKET_SECRET` and admin password `admin123` are known to everyone. A server started with them lets anyone log in as admin or print valid-looking tickets. | The server now **refuses to start in production** while any default secret, a weak admin password, or an admin account still using `admin123` is present. On a laptop it only prints a warning. New `python -m app.set_password <email>` changes the admin password. |
| 2 | **High** (on deploy) | With `PAYMENT_GATEWAY=mock` anyone can press "pay" on the fake payment page and get real tickets for free. | Refused in production unless `ALLOW_MOCK_GATEWAY_IN_PRODUCTION=true` is set on purpose (for a fake-money demo site only). |
| 3 | **Medium** | One script could hold every seat: each order holds up to 6 seats for 10 minutes and there was no limit on how many orders one visitor could make. Real buyers would see a sold-out show. | Per IP: max 40 new orders per 10 minutes (was 20; raised because a group ordering over one wifi, like the 20-order simulation plus retries, could hit it). Per email: max 3 unpaid orders at a time. Both can be changed in `.env`. |
| 4 | **Medium** | No limit on admin login attempts, so a password could be guessed by trying many. The login also answered faster for unknown emails, which revealed which emails are admins. | Max 10 login attempts per IP per 15 minutes; unknown emails take the same time as known ones. |
| 5 | **Low** | Order pages (`/orders/TTxxxxxx`) show the buyer's name and seats. Codes are random (about 1 billion options), but there was no limit on guessing them. | Max 300 order-page requests per IP per minute (an open order page uses 20). |
| 6 | **Medium** | CSV export: a buyer named `=HYPERLINK(...)` would turn into a live formula when the admin opens the CSV in Excel (so-called CSV injection). | Cells that start with `=`, `+`, `-` or `@` get a leading `'`, so Excel shows them as text. Phone numbers like `+62...` stay as they are. |
| 7 | **Low** | Names with line breaks could break the e-ticket email; extra form answers had no size limit. | Names may not contain control characters; form answers max 500 characters, at most 20, max 50 seat IDs per request. |
| 8 | **Low** | Hardening. | CORS no longer allows credentials (the admin login uses a token, not cookies) and only allows the headers the frontend uses; responses carry `nosniff`/`X-Frame-Options`; the API explorer `/docs` is switched off in production. |

All automated tests pass (`cd backend && pytest`), including 16 new ones in
`tests/test_security.py`. The Bab IV benchmark switches the abuse limits off for the
measurement, because it plays many buyers from one machine.

## Before deploying: checklist

Step by step for Vercel + Neon: [deploy-vercel.md](deploy-vercel.md).

1. In the server's environment (not in git) set:
   - `APP_ENV=production`
   - `JWT_SECRET` and `TICKET_SECRET`: two different random values, made with
     `python -c "import secrets; print(secrets.token_urlsafe(48))"`
   - `BOOTSTRAP_ADMIN_EMAIL` = the real admin email, `BOOTSTRAP_ADMIN_PASSWORD` = a
     strong password (10+ characters). It is only used to create the first admin on
     an empty database.
   - `FRONTEND_URL`, `BACKEND_URL` and `CORS_ORIGINS=["https://<frontend address>"]`
   - `PAYMENT_GATEWAY=midtrans` plus the Midtrans sandbox keys.
   - `TRUSTED_PROXY_HOPS=1` on Render/Railway/Fly, so the limits see the visitor's IP
     and not the host's proxy. Check after deploying: if every visitor seems to share
     one IP (limits hit too soon) or the host adds more proxies, adjust it.
2. Set the Midtrans notification URL to `https://<backend>/api/payments/notification`.
3. Uploaded pictures are kept on the server's disk (`backend/uploads`). Many free hosts
   wipe the disk on every redeploy, so use a persistent disk or
   `STORAGE_BACKEND=database` (see `app/storage.py`).

If the server refuses to start, its log lists exactly which setting is wrong.

## Known limits (not fixed, acceptable for now)

- Someone with many IP addresses and many email addresses can still hold many seats.
  Fully stopping that needs a CAPTCHA (e.g. Cloudflare Turnstile) on the order form.
- The limits are counted in memory per server process. With one backend process (how
  this app runs) that is exact; with several they become looser.
- The admin token is kept in the browser's `localStorage` for 12 hours. That is normal
  for this kind of app; it would only matter if another bug let someone run script on
  the admin page (none was found: React escapes all text).
- Changing an admin password does not log out existing sessions; changing
  `JWT_SECRET` does.
- All admins have the same rights (the OWNER/STAFF roles are not enforced yet).
