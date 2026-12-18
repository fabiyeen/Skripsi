"""End-to-end timing of real Midtrans (sandbox) payments, for the thesis (Bab IV).

Splits what the buyer experiences into three parts:

    t_bayar   settlement_time in Midtrans' own notification (Asia/Jakarta, 1 s resolution)
    t0        payments.settled_at  (our server applied the verified notification)
    t1        notifications.sent_at (the e-ticket email was accepted by the mail server)
    t_terima  when the email reached the buyer's inbox (optional, from --inbox CSV)

    gateway delay   = t0 - t_bayar      (outside our control)
    metric 1        = t1 - t0           (our system)
    mail delay      = t_terima - t1     (outside our control)

Only payments confirmed by the webhook give a fair gateway delay. A payment found by
the status poll (local laptop, or the buyer page asking first) includes the poll wait,
so the report shows the source of each payment and summarises webhook ones separately.

Usage (from backend/, with the same .env as the running server):
    python -m bench.sandbox_report --since 2026-12-20T10:00 --out sandbox.csv
    python -m bench.sandbox_report --since 2026-12-20T10:00 --inbox inbox.csv

inbox.csv has two columns, order_code and the arrival time as shown in the mail
header (e.g. "2026-12-20 17:03:15 +0700"); fill it for the emails you checked.
"""

import argparse
import csv
import statistics
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.db import SessionLocal

WIB = timezone(timedelta(hours=7))


def parse_midtrans_time(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=WIB)


def parse_any(s: str) -> datetime:
    s = s.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            d = datetime.strptime(s, fmt)
            return d if d.tzinfo else d.replace(tzinfo=WIB)
        except ValueError:
            pass
    return datetime.fromisoformat(s)


def pct(v: list[float], p: float) -> float:
    s = sorted(v)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def describe(name: str, v: list[float]) -> str:
    if not v:
        return f"{name:<28} (tidak ada data)"
    return (f"{name:<28} n={len(v):>3}  rata-rata={statistics.fmean(v):7.2f} s  P50={pct(v, .5):7.2f} s  "
            f"P95={pct(v, .95):7.2f} s  maks={max(v):7.2f} s")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True, help="only payments settled after this time (WIB if no zone)")
    ap.add_argument("--inbox", help="CSV order_code,arrival_time for the e-mails you checked")
    ap.add_argument("--out", default="sandbox-report.csv")
    a = ap.parse_args()
    since = parse_any(a.since.replace("T", " ") + (":00" if a.since.count(":") == 1 else ""))

    inbox = {}
    if a.inbox:
        with open(a.inbox, newline="", encoding="utf-8") as f:
            for row in csv.reader(f):
                if row and row[0] != "order_code":
                    inbox[row[0].strip()] = parse_any(row[1])

    with SessionLocal() as db:
        rows = db.execute(text("""
            SELECT o.order_code, p.settled_at, p.raw_payload,
                   (SELECT min(n.sent_at) FROM notifications n WHERE n.order_id = o.id
                      AND n.status = 'SENT') AS sent_at,
                   (SELECT a.detail->>'source' FROM audit_logs a WHERE a.order_id = o.id
                      AND a.action = 'ORDER_PAID' ORDER BY a.at LIMIT 1) AS source
            FROM payments p JOIN orders o ON o.id = p.order_id
            WHERE p.gateway = 'midtrans' AND p.status = 'SETTLED' AND p.settled_at >= :since
            ORDER BY p.settled_at
        """), {"since": since}).all()

    out = []
    for r in rows:
        raw = r.raw_payload or {}
        t_bayar = parse_midtrans_time(raw.get("settlement_time") or raw.get("transaction_time"))
        t_recv = inbox.get(r.order_code)
        out.append({
            "order_code": r.order_code,
            "source": r.source or "webhook",
            "t_bayar": t_bayar.isoformat() if t_bayar else "",
            "t0": r.settled_at.isoformat(),
            "t1": r.sent_at.isoformat() if r.sent_at else "",
            "t_terima": t_recv.isoformat() if t_recv else "",
            "jeda_gateway_s": round((r.settled_at - t_bayar).total_seconds(), 3) if t_bayar else "",
            "metrik1_s": round((r.sent_at - r.settled_at).total_seconds(), 3) if r.sent_at else "",
            "jeda_surel_s": round((t_recv - r.sent_at).total_seconds(), 3) if (t_recv and r.sent_at) else "",
            "total_pembeli_s": round((t_recv - t_bayar).total_seconds(), 3) if (t_recv and t_bayar) else "",
        })

    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]) if out else ["order_code"])
        w.writeheader()
        w.writerows(out)

    def col(key, only_webhook=False):
        return [o[key] for o in out if o[key] != "" and (not only_webhook or o["source"] == "webhook")]

    print(f"{len(out)} pembayaran Midtrans sandbox sejak {since.isoformat()}; "
          f"{sum(o['source'] == 'webhook' for o in out)} lewat webhook, "
          f"{sum(o['source'] != 'webhook' for o in out)} lewat polling status")
    print(describe("Jeda gateway (webhook)", col("jeda_gateway_s", True)))
    print(describe("Metrik 1 (t1 - t0)", col("metrik1_s")))
    print(describe("Jeda surel", col("jeda_surel_s")))
    print(describe("Total bayar -> kotak masuk", col("total_pembeli_s", True)))
    print(f"Berhasil (e-tiket terkirim): {len(col('metrik1_s'))}/{len(out)}")
    print(f"rincian per transaksi: {a.out}")


if __name__ == "__main__":
    main()
