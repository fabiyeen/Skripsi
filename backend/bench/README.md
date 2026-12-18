# Performance and correctness benchmark (thesis Bab IV)

Measures thesis metric 1 (order processing time) on the real backend and checks
that the seat hold never double-books under concurrency. Everything is scripted so
the numbers can be reproduced.

## What is measured

**Metric 1, order processing time**, exactly as the system records it
(`app/services/metrics.py`):

- `t0 = payments.settled_at`: the verified gateway webhook is applied
- `t1 = notifications.sent_at`: the e-ticket email is handed to the mail server
- target: P95 < 5 s (manual process in the draft: 15-20 minutes)

Each virtual buyer creates an order of 1-4 seats (`POST /api/orders`), then the
"gateway" immediately sends a signed settlement webhook to
`POST /api/payments/notification`, the same endpoint Midtrans would call. A fixed
number of buyers run at the same time (concurrency 1, 5, 10, 25, 50), 200 orders per
level (100 at concurrency 1). Three e-mail set-ups:

| Name | What happens to the e-ticket email |
|---|---|
| `file` | `EMAIL_BACKEND=console`, `.eml` written to disk, no network |
| `smtp` | real SMTP code path to a local sink (`bench/smtp_sink.py`) |
| `smtp500` | same, sink waits 500 ms per message to imitate a slower provider |

The script also records client-side response times of both endpoints and splits t0-t1
into two stages using the `TICKETS_ISSUED` audit-log row.

**Correctness under concurrency**

1. Double booking: K buyers (2, 10, 50, 100, 200) request the same seat at the same
   instant, 20 trials each. Pass = exactly one `201`, all others `409`, one live order
   per seat in the database.
2. Overlapping pairs: 50 buyers each grab a random pair of adjacent seats from a block
   of 6 (seat ids sent unsorted), 20 trials. Pass = no seat in two live orders, no
   errors (a deadlock would show up as a 500).
3. Duplicate webhooks: the same settlement is delivered 5 times at once for 50 orders.
   Pass = exactly one e-ticket email per order.

Every scenario starts from an empty database (`tiket_bench`, 900-seat venue) and a
fresh backend process (uvicorn, 1 worker, background hold sweep off).

## How to run

From `backend/`, Postgres running, venv active:

```bash
createdb -h localhost -U postgres tiket_bench    # once
pip install -r bench/requirements.txt            # once (benchmark only)
python -m bench.run_bench --out bench/results/my-run         # ~12 min
python -m bench.make_report bench/results/my-run             # tables + charts
python -m bench.run_bench --quick --out /tmp/smoke           # ~1 min smoke test
```

Options: `--emails file,smtp`, `--levels 1,10,50`, `--processing-only`,
`--correctness-only`. Set `BENCH_DATABASE_URL` / `BENCH_PORT` to change targets.
The report (Indonesian captions, ready for the thesis) lands in `<run>/report/`:
`tabel.md`, one CSV per table and the PNG charts. Add
`--before=bench/results/sebelum-perbaikan` to include the before/after comparison.

## Results of 8 Dec 2026

Raw data: `results/setelah-perbaikan/` (current code) and
`results/sebelum-perbaikan/` (before the webhook fix). Report:
`results/setelah-perbaikan/report/tabel.md`.

Metric 1, P95 in seconds (all 3,000 orders completed, 0 errors):

| Concurrent buyers | file | smtp | smtp500 |
|---|---|---|---|
| 1 | 0.12 | 0.13 | 0.63 |
| 5 | 0.53 | 0.58 | 1.11 |
| 10 | 0.98 | 1.10 | 1.66 |
| 25 | 2.52 | 2.73 | 3.31 |
| 50 | 2.90 | 3.41 | 3.61 |

The P95 target is met in every configuration. The slowest single order was 5.24 s
(1 of 200 orders at 50 concurrent buyers, smtp500). Throughput stays flat at about
10-11 paid orders per second, the limit of one Python worker generating QR codes.

Double booking: 7,240 requests over 100 single-seat trials and 1,000 overlapping-pair
requests, 0 double bookings, 0 errors. Duplicate webhooks: 250 deliveries, 50 emails.

### Bug found and fixed

The first run froze at 50 concurrent buyers. The webhook handler was `async def` but
used the blocking SQLAlchemy session, so its database calls ran on the event loop.
Once the 30 pooled connections were taken by other requests, the webhook blocked the
loop while waiting for a connection, and the requests holding connections could not
finish because they needed the loop. Only 46 of 200 orders completed in 180 s
(slowest 151 s, 120 errors, `QueuePool limit ... reached` in `server.log`).

Fix: `notification()` in `app/routers/payments.py` is now a plain `def`, so FastAPI
runs it in the thread pool. `tests/test_booking.py::test_db_endpoints_are_not_async`
guards against it coming back. Trade-off: the webhook now shares the thread pool with
ticket generation, so at 10-25 concurrent buyers P95 went up a little
(25 buyers: 1.35 s to 2.52 s), still far under 5 s.

## Limits of this test (state them in the thesis)

- Backend, PostgreSQL, SMTP sink and load generator run on one machine
  (4-core Xeon 2.1 GHz cloud VM, 15.7 GiB). A production server would also have
  network latency between the gateway, the server and the mail provider.
- No real payment gateway or mail provider: the mock gateway uses the same webhook
  endpoint and signature check, and the SMTP sink accepts mail locally. `smtp500`
  shows the effect of a slower provider; a real provider's latency should be measured
  once one is chosen.
- WhatsApp delivery is not implemented yet, so t1 is the email only.
- Buyers pay immediately after ordering. Real buyers take minutes, so real traffic is
  much more spread out than "50 webhooks at the same moment".
- The manual baseline (15-20 minutes) is the draft's estimate and still has to be
  confirmed in the stakeholder interview.

## Repeated runs and success rate (18 Dec 2026, thesis Tabel 4.11)

Added after the supervisor asked for iterations and a success rate.
`--repeats N` runs every (e-mail set-up, level) N times, each from an empty database,
a fresh server and a different random order plan (`seed = level + 1000 * rep`).
Every run now records `success_pct` (order 201 + webhook 200 + e-ticket sent before
the 180 s scenario timeout, out of all attempted orders) and
`within_5s_of_attempted_pct` (failed transactions count as over 5 s).

```bash
python -m bench.run_bench --processing-only --emails smtp,smtp500 --levels 1,5,10,25,50 --repeats 5 --out bench/results/my-repeats
python -m bench.run_bench --processing-only --emails smtp --levels 100 --repeats 3 --out bench/results/my-stress
```

Raw data: `results/pengulangan-2026-12-18/` (smtp, plus one 100-buyer run),
`results/pengulangan-2026-12-18-smtp500/`, `results/pengulangan-2026-12-18-stres100/`.
`gabungan-processing.json` merges them; `ringkasan-tabel-4-11.json` is the table.

| Level | smtp P95 mean ± sd (s) | smtp500 P95 mean ± sd (s) | Success |
|---|---|---|---|
| 1 | 0.09 ± 0.00 | 0.61 ± 0.01 | 100% |
| 5 | 0.46 ± 0.02 | 0.99 ± 0.03 | 100% |
| 10 | 0.85 ± 0.03 | 1.40 ± 0.03 | 100% |
| 25 | 2.13 ± 0.08 | 2.66 ± 0.05 | 100% |
| 50 | 2.72 ± 0.10 | 3.24 ± 0.15 | 100% |
| 100 (stress, smtp, 3 runs) | 230 / 600 succeeded (38.3%) | | |

All 9,000 orders at 1-50 concurrent buyers succeeded and none took 5 s or more.
At 100 concurrent buyers the single worker with a 30-connection pool runs out of
database connections: most failures are HTTP 500 on `POST /api/orders` after the
30 s pool timeout (before payment, so nothing is held or charged), a few on the
webhook (Midtrans would retry those, and the status poll would catch them).
No double booking at any level. Design limit: 50 buyers paying in the same second.

## Real Midtrans sandbox timing (`sandbox_report.py`)

Splits what a buyer experiences into gateway delay (`t0 - settlement_time`),
metric 1 (`t1 - t0`) and mail delay (`inbox arrival - t1`). Needs the app online
so the Midtrans webhook reaches it, and `PAYMENT_POLL_SECONDS=0` during the test so
payments are not picked up by the status poll first (the audit log records
`source=webhook|poll` on `ORDER_PAID`; the report keeps them apart).

```bash
python -m bench.sandbox_report --since 2026-12-20T10:00 --inbox inbox.csv
```
