# Run the system and the tests on your own computer

Step by step, for Windows, macOS or Linux. Commands are given for each system where
they differ. Plan for about 30 minutes the first time, mostly installing.

## 1. Install (once)

| Program | Why | Get it |
|---|---|---|
| Git | download the code | https://git-scm.com/downloads |
| Docker Desktop | runs the PostgreSQL database | https://www.docker.com/products/docker-desktop/ |
| Python 3.12 or 3.13 | runs the backend, tests and benchmark | https://www.python.org/downloads/ (Windows: tick **"Add python.exe to PATH"** in the installer) |
| Node.js 20 or newer | only for the web pages (step 5) | https://nodejs.org/ (LTS) |

After installing Docker Desktop, open it once and wait until it says it is running.
Then check in a terminal (Windows: **PowerShell**, macOS: **Terminal**):

```bash
git --version
docker --version
python --version      # macOS/Linux: if this fails, use python3 everywhere below
```

## 2. Download the code (once)

```bash
git clone https://github.com/fabiyeen/Skripsi.git
cd Skripsi
```

Later, to get the newest version: `git pull` inside the `Skripsi` folder.

## 3. Start the database

From the `Skripsi` folder (Docker Desktop must be running):

```bash
docker compose up -d
```

This starts PostgreSQL 16 on port 5432 (user `postgres`, password `postgres`).
If it says the port is in use, another PostgreSQL is already installed on your
computer: stop it, or uninstall it.

Create the two extra databases for the tests and the benchmark (once):

```bash
docker compose exec db createdb -U postgres tiket_test
docker compose exec db createdb -U postgres tiket_bench
```

"already exists" is fine. To stop the database later: `docker compose stop`.

## 4. Set up the backend (once)

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment. **Do this every time you open a new terminal:**

- Windows (PowerShell): `.venv\Scripts\Activate.ps1`
  (if it says scripts are disabled, run once:
  `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then try again)
- macOS / Linux: `source .venv/bin/activate`

Your prompt now starts with `(.venv)`. Install the packages:

```bash
pip install -r requirements.txt -r bench/requirements.txt
```

## 5. Run the app and click through it (optional)

Terminal 1, in `backend/` with `(.venv)` active:

```bash
copy .env.example .env        # macOS/Linux: cp .env.example .env
python -m app.seed
uvicorn app.main:app --reload
```

Terminal 2, from the `Skripsi` folder:

```bash
cd frontend
copy .env.example .env.local  # macOS/Linux: cp .env.example .env.local
npm install
npm run dev
```

Open http://localhost:3000. Pick seats, then press "pay" on the mock payment page.
The e-ticket is saved as an `.eml` file in `backend/outbox/` (open it with any mail
app). Admin dashboard: http://localhost:3000/admin, login `admin@example.com` /
`admin123`. Stop either terminal with Ctrl+C.

## 5a. Edit shows, prices and pictures (admin "Konten" menu)

Log in at http://localhost:3000/admin and open the **Konten** tab.

- **Produksi**: create a production, then press **Kelola** to edit the title, the
  synopsis and the poster (shown on the home page and on the seat-picking page),
  add/edit/delete schedules, open them for sale, and change the price per seat class.
- **Tampilan situs**: the big picture behind the home page title, the logo, the
  tagline, and the default prices for new schedules.
- **Gedung**: add a venue with a simple rectangular seat layout.

Rules worth knowing:

- A new price only applies to the next buyers. Orders that are already held or
  paid keep the price they got (it is copied into the order when the seats are held).
- A schedule or production that already has orders cannot be deleted; set its
  status to "Ditutup" instead.
- `SEAT_PRICES`, `THEATER_LOGO_URL` and `THEATER_TAGLINE` in `backend/.env` are now
  only the starting values. Once you save them in Konten, the saved values win;
  clearing them goes back to `.env`.
- Uploaded pictures are saved in `backend/uploads/` (not in git). Back that folder
  up together with the database. When the site is deployed, pictures should go to
  cloud storage instead; `backend/app/storage.py` explains where to plug that in.

**Updating from an older version:** `git pull`, then restart the backend. The new
`site_settings` table is created automatically at start-up; nothing else to run and
no new `.env` lines are needed. Existing shows and orders are kept.

## 5b. Pay with QRIS in the Midtrans sandbox (optional, no real money)

The mock payment page from step 5 is enough for tests. To see a real QRIS code instead,
use Midtrans' free **sandbox** (test mode). Nothing here costs money, and no real
e-wallet is charged.

**What happens:** the buyer picks seats, the order page shows a QRIS code with the
countdown, you "pay" it on Midtrans' simulator website, and within a few seconds the
page turns to "Pembayaran berhasil", the e-ticket lands in `backend/outbox/`, and the
order shows as PAID (method `qris`) in the admin dashboard.

**1. Get your sandbox keys (once)**

1. Sign up at https://dashboard.sandbox.midtrans.com (email + password, no business
   documents needed for sandbox).
2. Make sure the switch at the top says **Sandbox**, not Production.
3. Go to **Settings > Access Keys > General credentials** (not *BI-SNAP credentials*,
   a different API we don't use).
4. Press **Generate server key** and fill in:
   - Key name: `skripsi-local` (anything works)
   - Permissions: **Core API = Write** (makes the QRIS code and reads its status).
     Snap Checkout = Write only if you want to try `MIDTRANS_PAYMENT=snap`. Everything
     else: None.
   - Capabilities (Expire, Cancel, Refund): None. The system doesn't use them.
   - Expiry date: a custom date after your thesis defence, or No expiry. It is only
     a test key.
5. The key (starts with `SB-Mid-server-`) is shown **only once**. Paste it straight
   into `backend/.env` (step 2 below) before closing the pop-up.
6. On the same page, press the eye icon next to **Signature Secret Key** and copy that
   too. Midtrans uses it to sign its "paid" messages, and our system checks it.

Both keys are passwords. Put them only in `backend/.env`. Never paste them in a chat,
a screenshot, the thesis, or GitHub. `backend/.env` is already ignored by git.

**2. Put them in `backend/.env`**

Open `backend/.env` in a text editor (e.g. `notepad .env` in PowerShell inside
`backend/`) and set these three lines (add any that are missing):

```
PAYMENT_GATEWAY=midtrans
MIDTRANS_SERVER_KEY=SB-Mid-server-xxxxxxxxxxxxxxxx
MIDTRANS_SIGNATURE_KEY=xxxxxxxxxxxxxxxx
```

Leave `MIDTRANS_IS_PRODUCTION=false`. If your `.env` is older and has no
`MIDTRANS_PAYMENT` line, that's fine: QRIS is the default. Save, then restart the
backend (Ctrl+C, then `uvicorn app.main:app --reload` again). The frontend needs no
change.

**3. Buy a ticket and pay with the simulator**

1. Open http://localhost:3000, pick a seat, fill in the form, continue.
2. The order page shows a QR code. Under it, press **Salin URL gambar QR**.
3. Open the QRIS simulator: https://simulator.sandbox.midtrans.com/v2/qris/index
   (the order page links to it too). Paste the URL into the field and press the
   button to look it up, then press **Pay**.
4. Go back to the order page. Within about 5 seconds it switches to "Pembayaran
   berhasil" by itself.

If the simulator says the QR is not found, your account may be older and use the old
simulator: https://simulator.sandbox.midtrans.com/qris/index

**How the system notices the payment.** Midtrans normally tells our server by calling
a webhook (`/api/payments/notification`). On your laptop Midtrans cannot reach
`localhost`, so the backend also asks Midtrans every 5 seconds
(`GET /v2/{order_id}/status`) and while the order page is open. Both paths check
Midtrans' `signature_key` and run the same code, so a payment is counted exactly once.
When the app is on a public server later, set the Payment Notification URL in the
dashboard (**Settings > Configuration**, field "Payment Notification URL") to
`https://<your-backend>/api/payments/notification`.

To go back to the mock page, set `PAYMENT_GATEWAY=mock` and restart the backend.
The tests and the benchmark always use the mock, so they never need a key.

## 6. Run the automated tests (about 10 seconds)

In `backend/`, `(.venv)` active, database running:

```bash
pytest
```

Expected last line: `28 passed`. They cover the whole booking flow, QRIS against a
fake Midtrans (charge, polling, forged answers), 30 buyers racing
for one seat, hold expiry, late and failed payments, webhook signature and
duplicates, the admin dashboard and the metric calculations.

## 7. Run the Bab IV benchmark (about 10-20 minutes)

In `backend/`, `(.venv)` active, database running. Stop the app from step 5 first
(Ctrl+C) so it doesn't compete for the computer. Close heavy programs too.

```bash
python -m bench.run_bench --out bench/results/my-run
python -m bench.make_report bench/results/my-run
```

The first command prints one line per scenario while it runs. The second makes the
tables and charts. Results land in `backend/bench/results/my-run/`:

- `report/tabel.md`: all tables in Indonesian, plus your computer's specs
- `report/*.png`: the charts (Gambar), `report/*.csv`: the tables for Word/Excel
- `processing.json`, `race.json`, ...: raw data per order

Quick check that everything works (about 1 minute): `python -m bench.run_bench --quick --out bench/results/smoke`

Your numbers will differ from the ones in the thesis draft because your computer is
different. That is expected. Use **one** run for the thesis, and state the computer it
ran on. `tabel.md` lists the specs at the top. The method and its limits are in
[backend/bench/README.md](../backend/bench/README.md).

## Problems

| Message | Fix |
|---|---|
| `connection refused` / `could not connect to server` | Docker Desktop not running, or `docker compose up -d` not done |
| `database "tiket_test" does not exist` (or `tiket_bench`) | run the two `createdb` commands in step 3 |
| `MIDTRANS_SERVER_KEY is not set` | step 5b part 2: the key line in `backend/.env` is empty, or the backend was not restarted |
| "Gagal menghubungi payment gateway: ... 401" | wrong key, or a Production key with `MIDTRANS_IS_PRODUCTION=false`. Copy the Server Key again from the **Sandbox** dashboard |
| "Gagal menghubungi payment gateway: ... 403" | the server key has no Core API permission: generate a new one with Core API = Write |
| Page stays on "Menunggu pembayaran" after Pay, backend log says `bad signature` | `MIDTRANS_SIGNATURE_KEY` is missing or wrong: copy the Signature Secret Key again |
| "Gagal menghubungi payment gateway: ... 402" | QRIS/GoPay is off for your account: Midtrans sandbox dashboard, **Settings > Payment**, turn on QRIS / GoPay |
| `python` not found (Windows) | reinstall Python with "Add python.exe to PATH" ticked, or use `py` instead of `python` |
| `No module named ...` | the virtual environment isn't active: activate it (step 4) |
| `address already in use` on port 8001 (benchmark) | a previous run is still alive: close that terminal, or set another port, e.g. `$env:BENCH_PORT=8011` (PowerShell) / `BENCH_PORT=8011` before the command (macOS/Linux) |

These steps were tested on Linux. Windows and macOS use the same Python code and only
differ in the commands shown. If something fails on Windows, WSL (Ubuntu) with the
Linux commands is the fallback.
