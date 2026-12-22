# Put the app online (Vercel + Neon, free)

Website, backend and database for the simulation and demo. Plan about 30 minutes.

| Part | Where | Why |
|---|---|---|
| Website + backend | [Vercel](https://vercel.com), Hobby plan | Free, no sleeping server that needs a minute to wake up, and it can send email through Gmail (Render's free plan blocks that) |
| Database + uploaded pictures | [Neon](https://neon.com) PostgreSQL, Free plan, Singapore | Free, no credit card, added from inside Vercel |
| Payments | Midtrans **sandbox** | No real money |
| E-ticket email | A Gmail account | Free; Google limits how many emails a day |

Vercel's free plan is for non-commercial use. That fits a thesis demo. Before selling real
tickets, move to a paid plan and the Midtrans production keys.

**Passwords and keys go only into Vercel's settings page.** Never in a chat, a
screenshot, the thesis or GitHub.

Do the steps in this order. The app goes online at step 5.

## 1. Collect five things first

1. **Midtrans sandbox Server Key and Signature Secret Key.** You may already have them in
   `backend/.env` on your laptop. If not: [run-it-yourself.md](run-it-yourself.md), section 5b.
2. **A Gmail address** that will send the tickets.
3. **An app password for that Gmail** (16 letters; it is not the normal password). Turn on
   2-Step Verification for the account, then make one at
   https://myaccount.google.com/apppasswords. Remove the spaces when you paste it.
4. **An admin password** for the website: 10 or more characters, not used elsewhere.
5. **Two random secrets.** Run this on your laptop; it prints two lines to copy:

   ```
   python -c "import secrets; print('JWT_SECRET=' + secrets.token_urlsafe(48)); print('TICKET_SECRET=' + secrets.token_urlsafe(48))"
   ```

## 2. Open the Vercel project

Open the project `tiket-akshaya` in your [Vercel dashboard](https://vercel.com/dashboard).
It is empty, linked to this repo, and set to run in Singapore.

(Making it yourself instead: https://vercel.com/new, import `Skripsi`, keep the root
folder as it is, framework preset **Services**. Do steps 3 and 4 before deploying, and set
Settings > Functions > region to Singapore.)

## 3. Add the database

1. Open https://vercel.com/marketplace/neon and press **Install**.
2. Choose **Create New Neon Account**, then your team.
3. Region: **Singapore**. Turn **Auth** off (we don't use it). Plan: **Free**. Press **Create**.
4. At **Connect a Project** choose `tiket-akshaya`, environment **Production**, and leave
   the prefix empty. This adds `DATABASE_URL` by itself; you never need to copy it.

## 4. Add the settings

In the project: **Settings > Environment Variables > Add**. Fill in the block below in a
text editor, copy all of it, and paste it into the **Key** field. Vercel splits it into
separate rows. Choose the **Production** environment, then save.

```
APP_ENV=production
SERVERLESS=true
STORAGE_BACKEND=database
SEED_DEMO_DATA=true
TRUSTED_PROXY_HOPS=1
NEXT_PUBLIC_API_URL=/
FRONTEND_URL=https://tiket-akshaya.vercel.app
BACKEND_URL=https://tiket-akshaya.vercel.app
CORS_ORIGINS=["https://tiket-akshaya.vercel.app"]
THEATER_NAME=Akshaya Performing Arts
THEATER_TAGLINE=Komunitas seni pertunjukan di Gading Serpong
CONTACT_INSTAGRAM=akshayaperformingarts
PAYMENT_GATEWAY=midtrans
MIDTRANS_PAYMENT=qris
MIDTRANS_IS_PRODUCTION=false
PAYMENT_POLL_SECONDS=0
MIDTRANS_SERVER_KEY=...
MIDTRANS_SIGNATURE_KEY=...
EMAIL_BACKEND=smtp
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your.address@gmail.com
EMAIL_FROM=your.address@gmail.com
SMTP_PASSWORD=...
JWT_SECRET=...
TICKET_SECRET=...
BOOTSTRAP_ADMIN_EMAIL=your.address@gmail.com
BOOTSTRAP_ADMIN_PASSWORD=...
```

Set `MIDTRANS_SERVER_KEY`, `MIDTRANS_SIGNATURE_KEY`, `SMTP_PASSWORD`, `JWT_SECRET`,
`TICKET_SECRET` and `BOOTSTRAP_ADMIN_PASSWORD` to type **Secret** if Vercel asks.

`SEED_DEMO_DATA=true` fills the empty database once with a sample venue and two shows,
which you can edit in Admin > Konten. `BOOTSTRAP_ADMIN_PASSWORD` must be 10 or more
characters and not something like `admin123`, or the app refuses to start. It is used the
first time the app starts; changing it later does not change a good admin password.

## 5. Go online

1. Merge the deploy pull request on GitHub. Vercel builds `main` by itself (2 to 5 minutes);
   watch it in the project's **Deployments** tab. From now on every merge to `main` goes live.
2. When it says **Ready**, open the project's **Domains** page. If the address is not
   `tiket-akshaya.vercel.app`, correct `FRONTEND_URL`, `BACKEND_URL` and `CORS_ORIGINS`
   (step 4), then Deployments > ... > **Redeploy**.
3. Open `https://<address>/api/health`. It should show `{"ok":true}`. If it shows an error,
   see "When something is wrong" below.

## 6. Tell Midtrans the address

In https://dashboard.sandbox.midtrans.com, **Settings > Configuration**, set
**Payment Notification URL** to:

```
https://<address>/api/payments/notification
```

## 7. Test it once, start to finish

1. Open the website on your phone, order one seat with your own email.
2. Pay with the QRIS simulator (section 5b of run-it-yourself.md, "Buy a ticket").
3. The page turns to "Pembayaran berhasil" and the e-ticket arrives by email (check Spam).
4. Log in at `/admin/login`, open the show, and check that the order is PAID.
5. On your phone, open Admin > Check-in, tap "Scan dengan kamera", allow the camera, and point it
   at the ticket's QR (shown on another screen). It says "SILAKAN MASUK"; scan it again after a few
   seconds and it says "SUDAH DIPAKAI". Use Chrome or Safari, not the browser inside WhatsApp or Instagram.

## 8. The 30 payments for Bab IV

Make and pay 30 orders on the website. Two safety limits matter here: at most 3 unpaid
orders per email at a time, and 40 new orders per 10 minutes from one internet connection.
So pay each order before making the next.

While paying, keep the simulator tab in front (the order page asks Midtrans itself while
it is visible, and the report counts those payments separately from webhook ones).

Then on your laptop, in `backend/` with `(.venv)` active, using the connection string from
Vercel > Storage > your database > **Open in Neon** > **Connect**:

```
$env:DATABASE_URL="postgresql://..."
python -m bench.sandbox_report --since 2026-12-23T10:00 --out sandbox.csv
Remove-Item Env:DATABASE_URL
```

Do the last line: without it, that PowerShell window keeps using the online database. Never
run `pytest` or `run_bench` in that window, because the tests erase the database they use.

## When something is wrong

| You see | Do this |
|---|---|
| `/api/health` gives an error 500 | Vercel project > **Logs**. "Refusing to start in production" is followed by the exact setting to fix. After changing a setting, **Redeploy**. |
| Build failed | Deployments > the failed one > **Build Logs**, last lines. |
| "Gagal menghubungi payment gateway" / no QR code | Wrong Midtrans key, or QRIS is off: sandbox dashboard, Settings > Payment. |
| Paid, but the page only changes while it is open | Midtrans cannot reach the webhook: check the address in step 6. |
| Paid, but no email | Check Spam, then Vercel Logs for "sending e-ticket failed". Usually the app password or `SMTP_USERNAME`. After fixing it, press resend in the admin page. |
| First page load is slow (a few seconds) | Normal after a quiet period: the free database and backend wake up. Open the site a minute before the simulation starts. |

## What is different from the laptop

- Uploaded pictures are kept in the database, because Vercel has no permanent disk.
- The e-ticket is sent before the webhook is answered, because Vercel may pause the app
  right after an answer. Metric 1 (`sent_at - settled_at`) is measured the same way.
- Unpaid seats become free again when their time runs out, also while no server is running:
  every read and every new order checks the time.
- The per-visitor limits are counted per running copy of the server, so they can be looser.
- The Bab IV load test numbers came from a different machine. They do not describe this server.
