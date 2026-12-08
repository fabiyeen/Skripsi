"""Turn bench/results/<run>/ into tables (CSV + Markdown) and charts (PNG) for Bab IV.

    python -m bench.make_report                      # latest run
    python -m bench.make_report bench/results/<run>  # a specific run

Captions and labels are in Indonesian because they go straight into the thesis.
"""

import csv
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402

BENCH_DIR = Path(__file__).resolve().parent
TARGET_S = 5.0
BASELINE_MIN = (15, 20)  # manual process from the thesis draft, still to be confirmed in the interview

# Reference categorical palette (fixed order) + text inks
C1, C2, C3 = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
EMAIL_LABEL = {"file": "Berkas .eml (tanpa jaringan)", "smtp": "SMTP lokal",
               "smtp500": "SMTP + jeda 500 ms"}
EMAIL_COLOR = {"file": C1, "smtp": C2, "smtp500": C3}
EMAIL_MARK = {"file": "o", "smtp": "s", "smtp500": "^"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 200, "savefig.bbox": "tight",
})


def f(x, d=3):
    return "-" if x is None else f"{x:.{d}f}"


def write_table(out: Path, name: str, header: list[str], rows: list[list], caption: str) -> str:
    with open(out / f"{name}.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    md = [f"**{caption}**", "", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    md += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(md) + "\n"


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--before=")]
    before_arg = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--before=")), None)
    run = Path(args[0]) if args else BENCH_DIR / "results" / "setelah-perbaikan"
    out = run / "report"
    out.mkdir(exist_ok=True)
    env = json.loads((run / "environment.json").read_text())
    proc = json.loads((run / "processing.json").read_text())
    race = json.loads((run / "race.json").read_text())
    ov = json.loads((run / "overlap.json").read_text())
    dup = json.loads((run / "duplicate_webhooks.json").read_text())
    emails = [e for e in EMAIL_LABEL if any(r["email"] == e for r in proc)]
    levels = sorted({r["concurrency"] for r in proc})
    md = []

    # ---------------- Table: metric 1
    rows = []
    for r in proc:
        p = r["processing_s"]
        rows.append([EMAIL_LABEL[r["email"]], r["concurrency"], r["completed"], f(p["mean"]), f(p["p50"]),
                     f(p["p95"]), f(p["max"]), f(r["under_5s_pct"], 1), f(r["throughput_orders_per_s"], 1),
                     r["error_count"]])
    md.append(write_table(out, "tabel-waktu-pemrosesan", [
        "Pengiriman e-mail", "Pembeli bersamaan", "Pesanan", "Rata-rata (s)", "P50 (s)", "P95 (s)",
        "Maks (s)", "< 5 s (%)", "Throughput (pesanan/s)", "Galat"], rows,
        "Tabel 4.x Waktu pemrosesan pesanan (t1 tiket terkirim - t0 pembayaran terverifikasi)"))

    # ---------------- Table: API latency (client side)
    rows = []
    for r in proc:
        rows.append([EMAIL_LABEL[r["email"]], r["concurrency"], f(r["order_ms"]["p50"], 0),
                     f(r["order_ms"]["p95"], 0), f(r["webhook_ms"]["p50"], 0), f(r["webhook_ms"]["p95"], 0)])
    md.append(write_table(out, "tabel-latensi-api", [
        "Pengiriman e-mail", "Pembeli bersamaan", "Buat pesanan P50 (ms)", "Buat pesanan P95 (ms)",
        "Webhook P50 (ms)", "Webhook P95 (ms)"], rows,
        "Tabel 4.x Waktu respons API dari sisi klien"))

    # ---------------- Table: stage breakdown
    rows = []
    for r in proc:
        rows.append([EMAIL_LABEL[r["email"]], r["concurrency"], f(r["to_issued_s"]["p50"]),
                     f(r["issued_to_sent_s"]["p50"]), f(r["processing_s"]["p50"])])
    md.append(write_table(out, "tabel-rincian-tahap", [
        "Pengiriman e-mail", "Pembeli bersamaan", "t0 -> tiket terbit, P50 (s)",
        "Tiket terbit -> e-mail terkirim, P50 (s)", "Total P50 (s)"], rows,
        "Tabel 4.x Rincian waktu per tahap (median)"))

    # ---------------- Table: race
    rows = [[a["k"], a["trials"], a["requests"], a["total_201"], a["total_409"], a["total_other"],
             f"{a['trials_exactly_one_winner']}/{a['trials']}", a["double_bookings"]] for a in race["summary"]]
    md.append(write_table(out, "tabel-uji-double-booking", [
        "Pembeli rebutan 1 kursi", "Percobaan", "Total permintaan", "Berhasil (201)", "Ditolak (409)",
        "Galat lain", "Percobaan dengan tepat 1 pemenang", "Double booking"], rows,
        "Tabel 4.x Hasil uji double booking (banyak pembeli memilih kursi yang sama bersamaan)"))

    s = ov["summary"]
    rows = [[ov["buyers"], ov["trials"], s["requests"], s["total_201"], s["total_409"], s["total_other"],
             f(s["winners_per_trial"]["mean"], 2), s["seats_double_booked"]]]
    md.append(write_table(out, "tabel-uji-kursi-berpasangan", [
        "Pembeli per percobaan", "Percobaan", "Total permintaan", "Berhasil (201)", "Ditolak (409)",
        "Galat lain (termasuk deadlock)", "Rata-rata pemenang per blok 6 kursi", "Kursi terjual ganda"], rows,
        "Tabel 4.x Uji rebutan pasangan kursi yang saling tumpang tindih"))

    rows = [[dup["orders"], dup["copies_per_order"], dup["webhook_requests"], dup["http_200"],
             dup["orders_with_exactly_one_email"], dup["orders_with_more_than_one_email"], dup["tickets_issued"]]]
    md.append(write_table(out, "tabel-uji-webhook-ganda", [
        "Pesanan", "Salinan webhook per pesanan", "Total webhook", "HTTP 200", "Pesanan dengan tepat 1 e-mail",
        "Pesanan dengan > 1 e-mail", "Tiket terbit"], rows,
        "Tabel 4.x Uji idempotensi webhook (notifikasi pembayaran yang sama dikirim 5 kali bersamaan)"))

    # ---------------- Chart 1: P95 vs concurrency
    fig, ax = plt.subplots(figsize=(7, 4))
    ymax = 0
    for e in emails:
        rs = sorted([r for r in proc if r["email"] == e], key=lambda r: r["concurrency"])
        xs = [r["concurrency"] for r in rs]
        ys = [r["processing_s"]["p95"] for r in rs]
        ymax = max(ymax, max(ys))
        ax.plot(xs, ys, color=EMAIL_COLOR[e], marker=EMAIL_MARK[e], markersize=7, linewidth=2,
                label=EMAIL_LABEL[e])
    ax.axhline(TARGET_S, color=INK2, linestyle="--", linewidth=1.2)
    ax.text(levels[-1], TARGET_S, "target P95 < 5 s ", va="bottom", ha="right", color=INK2, fontsize=9)
    ax.set_xscale("log")
    ax.set_xticks(levels, [str(x) for x in levels])
    ax.minorticks_off()
    ax.set_ylim(0, max(TARGET_S, ymax) * 1.15)
    ax.set_xlabel("Jumlah pembeli yang membayar bersamaan")
    ax.set_ylabel("P95 waktu pemrosesan (detik)")
    ax.legend(loc="center left", bbox_to_anchor=(0, 0.6))
    fig.savefig(out / "gambar-p95-vs-konkurensi.png")
    plt.close(fig)

    # ---------------- Chart 2: distribution per concurrency (smtp, the realistic path)
    main_email = "smtp" if "smtp" in emails else emails[0]
    rs = sorted([r for r in proc if r["email"] == main_email], key=lambda r: r["concurrency"])
    fig, ax = plt.subplots(figsize=(7, 4))
    data = [[o["processing_s"] for o in r["orders"]] for r in rs]
    bp = ax.boxplot(data, tick_labels=[str(r["concurrency"]) for r in rs], whis=(5, 95), showfliers=True,
                    patch_artist=True, widths=0.5,
                    medianprops={"color": INK, "linewidth": 1.5},
                    flierprops={"marker": "o", "markersize": 3, "markerfacecolor": C2, "markeredgecolor": "none",
                                "alpha": 0.6})
    for b in bp["boxes"]:
        b.set(facecolor=C2 + "55", edgecolor=C2, linewidth=1.2)
    for part in ("whiskers", "caps"):
        for line in bp[part]:
            line.set(color=C2, linewidth=1.2)
    ax.axhline(TARGET_S, color=INK2, linestyle="--", linewidth=1.2)
    ax.text(0.55, TARGET_S, "target 5 s", va="bottom", color=INK2, fontsize=9)
    ax.set_ylim(0, max(TARGET_S, max(max(d) for d in data)) * 1.15)
    ax.set_xlabel("Jumlah pembeli yang membayar bersamaan")
    ax.set_ylabel("Waktu pemrosesan per pesanan (detik)")
    fig.savefig(out / "gambar-sebaran-waktu.png")
    plt.close(fig)

    # ---------------- Chart 3: manual baseline vs system (log scale)
    worst = max(proc, key=lambda r: r["processing_s"]["p95"])
    typical = next((r for r in proc if r["email"] == main_email and r["concurrency"] == 1), proc[0])
    labels = ["Proses manual\n(perkiraan draf)", "Sistem, 1 pembeli\n(P95)",
              f"Sistem, {worst['concurrency']} bersamaan\n(P95, kondisi terberat)"]
    vals = [BASELINE_MIN[1] * 60, typical["processing_s"]["p95"], worst["processing_s"]["p95"]]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    bars = ax.barh(labels, vals, color=[INK2, C1, C1], height=0.5)
    ax.barh(labels[0], BASELINE_MIN[0] * 60, color="#9c9c9c", height=0.5)
    ax.set_xscale("log")
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    texts = [f"{BASELINE_MIN[0]}-{BASELINE_MIN[1]} menit", f"{vals[1]:.2f} detik", f"{vals[2]:.2f} detik"]
    for b, t in zip(bars, texts):
        x_lbl = b.get_width() * 1.15
        if x_lbl < TARGET_S < x_lbl * 6:  # keep the label clear of the target line
            x_lbl = TARGET_S * 1.25
        ax.text(x_lbl, b.get_y() + b.get_height() / 2, t, va="center", color=INK, fontsize=9)
    ax.axvline(TARGET_S, color=INK2, linestyle="--", linewidth=1.2)
    ax.text(TARGET_S * 1.08, 1.0, "target 5 s", color=INK2, fontsize=9, va="top",
            transform=ax.get_xaxis_transform())
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_xlim(0.05, 20000)
    ax.set_xlabel("Waktu dari pembayaran sampai tiket diterima (detik, skala logaritmik)")
    fig.savefig(out / "gambar-manual-vs-sistem.png")
    plt.close(fig)

    # ---------------- Chart 4: stage breakdown (median), main email path
    fig, ax = plt.subplots(figsize=(7, 3.8))
    xs = [str(r["concurrency"]) for r in rs]
    a = [r["to_issued_s"]["p50"] for r in rs]
    b = [r["issued_to_sent_s"]["p50"] for r in rs]
    ax.bar(xs, a, color=C1, width=0.55, label="Pembayaran terverifikasi -> tiket terbit")
    ax.bar(xs, b, bottom=a, color=C3, width=0.55, label="Tiket terbit -> e-mail terkirim", edgecolor="white",
           linewidth=2)
    ax.set_xlabel("Jumlah pembeli yang membayar bersamaan")
    ax.set_ylabel("Median waktu (detik)")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left")
    fig.savefig(out / "gambar-rincian-tahap.png")
    plt.close(fig)

    # ---------------- Before/after the webhook fix (optional)
    extra_caps = ""
    if before_arg:
        before = json.loads((Path(before_arg) / "processing.json").read_text())
        after = {r["concurrency"]: r for r in proc if r["email"] == before[0]["email"]}
        rows, xs, yb, ya = [], [], [], []
        for b in sorted(before, key=lambda r: r["concurrency"]):
            a_ = after.get(b["concurrency"])
            if not a_:
                continue
            pb = 100 * b["completed"] / b["n_orders"]
            pa = 100 * a_["completed"] / a_["n_orders"]
            rows.append([b["concurrency"], b["n_orders"], f"{b['completed']} ({pb:.0f}%)",
                         f(b["processing_s"]["p95"]), f(b["processing_s"]["max"], 1), b["error_count"],
                         f"{a_['completed']} ({pa:.0f}%)", f(a_["processing_s"]["p95"]),
                         f(a_["processing_s"]["max"], 1), a_["error_count"]])
            xs.append(str(b["concurrency"]))
            yb.append(pb)
            ya.append(pa)
        md.append(write_table(out, "tabel-sebelum-sesudah-perbaikan", [
            "Pembeli bersamaan", "Pesanan", "Sebelum: selesai", "Sebelum: P95 (s)", "Sebelum: maks (s)",
            "Sebelum: galat", "Sesudah: selesai", "Sesudah: P95 (s)", "Sesudah: maks (s)", "Sesudah: galat"],
            rows, "Tabel 4.x Perbandingan sebelum dan sesudah perbaikan handler webhook "
                  "(pengiriman e-mail ke berkas, batas waktu 180 s per skenario)"))
        fig, ax = plt.subplots(figsize=(7, 3.8))
        import numpy as np
        x = np.arange(len(xs))
        w = 0.36
        b1 = ax.bar(x - w / 2 - 0.01, yb, w, color=C2, label="Sebelum perbaikan")
        b2 = ax.bar(x + w / 2 + 0.01, ya, w, color=C1, label="Sesudah perbaikan")
        for bars in (b1, b2):
            for bar in bars:
                if bar.get_height() < 99.5:
                    ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2,
                            f"{bar.get_height():.0f}%", ha="center", color=INK, fontsize=9)
        ax.set_xticks(x, xs)
        ax.set_ylim(0, 115)
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.grid(axis="x", visible=False)
        ax.set_xlabel("Jumlah pembeli yang membayar bersamaan")
        ax.set_ylabel("Pesanan yang tiketnya terkirim (%)")
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.12), ncol=2)
        fig.savefig(out / "gambar-sebelum-sesudah-perbaikan.png")
        plt.close(fig)
        extra_caps = ("- **Gambar 4.x** Persentase pesanan yang e-tiketnya terkirim dalam batas 180 detik, "
                      "sebelum dan sesudah perbaikan handler webhook (`gambar-sebelum-sesudah-perbaikan.png`).\n")

    caps = f"""## Keterangan gambar

- **Gambar 4.x** P95 waktu pemrosesan pesanan terhadap jumlah pembeli yang membayar bersamaan
  (`gambar-p95-vs-konkurensi.png`). Garis putus-putus = target P95 < 5 detik.
- **Gambar 4.x** Sebaran waktu pemrosesan per pesanan, jalur SMTP
  (`gambar-sebaran-waktu.png`). Kotak = kuartil 1-3, garis tengah = median, kumis = persentil 5-95.
- **Gambar 4.x** Perbandingan waktu pemrosesan proses manual dan sistem (`gambar-manual-vs-sistem.png`).
  Angka proses manual (15-20 menit) masih perkiraan dari draf dan perlu dikonfirmasi lewat wawancara.
- **Gambar 4.x** Rincian median waktu per tahap pemrosesan, jalur SMTP (`gambar-rincian-tahap.png`).
""" + extra_caps
    envmd = (f"## Lingkungan pengujian\n\n- CPU: {env['cpu']} ({env['cores']} inti), RAM {env['memory']}\n"
             f"- OS: {env['os']}\n- Python {env['python']}, PostgreSQL {env['postgres']}, "
             f"uvicorn {env['uvicorn_workers']} worker, pool koneksi DB {env['db_pool']}\n"
             f"- Server, basis data, SMTP sink, dan generator beban berjalan di mesin yang sama.\n"
             f"- Waktu uji: {env['timestamp']}\n")
    (out / "tabel.md").write_text("# Hasil pengujian (dibuat otomatis)\n\n" + envmd + "\n" + "\n".join(md) + "\n" + caps)
    print(f"report in {out}")


if __name__ == "__main__":
    main()
