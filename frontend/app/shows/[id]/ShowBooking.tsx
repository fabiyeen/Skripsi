"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import Icon from "@/components/Icon";
import Poster from "@/components/Poster";
import SeatMap from "@/components/SeatMap";
import Stepper from "@/components/Stepper";
import { api, ApiError, longDate, rupiah, timeOnly, type OrderCreated, type Seat, type ShowDetail } from "@/lib/api";
import { useConfig } from "@/lib/config";
import { useLiveSeats, type SeatUpdate } from "@/lib/useLiveSeats";

export default function ShowBooking({ showId }: { showId: string }) {
  const config = useConfig();
  const router = useRouter();
  const [show, setShow] = useState<ShowDetail | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [step, setStep] = useState<"seats" | "details">("seats");
  const [form, setForm] = useState({ full_name: "", email: "", phone_wa: "" });
  const [extra, setExtra] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [synopsisOpen, setSynopsisOpen] = useState(false);
  const topRef = useRef<HTMLDivElement>(null);

  const [flash, setFlash] = useState<Set<string>>(new Set());
  const [announce, setAnnounce] = useState("");

  const load = useCallback(() => {
    api<ShowDetail>(`/api/shows/${showId}`).then((data) => {
      setShow(data);
      // If someone else took a seat we had selected, drop it from the selection.
      const free = new Set(data.seats.filter((s) => s.status === "AVAILABLE").map((s) => s.id));
      setSelected((cur) => {
        const next = new Set([...cur].filter((id) => free.has(id)));
        return next.size === cur.size ? cur : next;
      });
    }).catch((e) => setError(e.message));
  }, [showId]);

  useEffect(() => { load(); }, [load]);

  // Live seat map: the backend pushes status changes (Server-Sent Events), so a seat
  // someone else just took turns "sedang dipesan" here within about a second.
  const applyLive = (u: SeatUpdate) => {
    if (!show) return;
    const changed = show.seats.filter((s) => u.seats[s.id] && u.seats[s.id] !== s.status);
    if (changed.length === 0) return;
    const seats = show.seats.map((s) => (u.seats[s.id] ? { ...s, status: u.seats[s.id] } : s));
    const count = (st: string) => seats.filter((s) => s.status === st).length;
    setShow({ ...show, seats, available: count("AVAILABLE"), held: count("HELD"), booked: count("BOOKED") });
    setFlash(new Set(changed.map((s) => s.id)));
    setTimeout(() => setFlash(new Set()), 1700);

    const lost = changed.filter((s) => selected.has(s.id) && u.seats[s.id] !== "AVAILABLE");
    if (lost.length) {
      const next = new Set([...selected].filter((id) => !lost.some((s) => s.id === id)));
      setSelected(next);
      setError(`Kursi ${lost.map((s) => s.label).join(", ")} baru saja dipesan orang lain. Silakan pilih kursi lain.`);
      if (next.size === 0 && step === "details") setStep("seats");
    } else if (!u.full) {
      const taken = changed.filter((s) => u.seats[s.id] !== "AVAILABLE").map((s) => s.label);
      const freed = changed.filter((s) => u.seats[s.id] === "AVAILABLE").map((s) => s.label);
      setAnnounce([taken.length && `Kursi ${taken.join(", ")} baru saja dipesan.`, freed.length && `Kursi ${freed.join(", ")} kembali tersedia.`].filter(Boolean).join(" "));
    }
  };
  // checked when the page loads; the backend checks again when the order is made
  const [openedAt] = useState(() => Date.now());
  const closed = !!show && (show.status !== "ON_SALE" || new Date(show.starts_at).getTime() <= openedAt);
  const live = useLiveSeats(show ? showId : null, applyLive, load);

  const toggle = (s: Seat) => {
    if (closed) return;
    setError("");
    const next = new Set(selected);
    if (next.has(s.id)) next.delete(s.id);
    else if (config && next.size >= config.max_seats_per_order) {
      setError(`Maksimal ${config.max_seats_per_order} kursi per pesanan`);
      return;
    } else next.add(s.id);
    setSelected(next);
  };

  const goTo = (s: "seats" | "details") => {
    setStep(s);
    setError("");
    topRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const longSynopsis = (show?.event_description?.length ?? 0) > 220 || (show?.event_description?.split("\n").length ?? 0) > 3;
  const chosen = (show?.seats.filter((s) => selected.has(s.id)) ?? []).sort((a, b) => a.label.localeCompare(b.label, "id", { numeric: true }));
  const total = chosen.reduce((sum, s) => sum + Number(s.price), 0);
  const byClass = chosen.reduce<Record<string, { n: number; sum: number }>>((m, s) => {
    m[s.seat_class] ??= { n: 0, sum: 0 };
    m[s.seat_class].n += 1;
    m[s.seat_class].sum += Number(s.price);
    return m;
  }, {});

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await api<OrderCreated>("/api/orders", {
        method: "POST",
        body: JSON.stringify({ show_id: showId, show_seat_ids: [...selected], buyer: form, extra_fields: extra }),
      });
      // Go to the payment page (gateway or mock). If creating the payment failed,
      // the order page lets the buyer retry while the hold lasts.
      const url = new URL(res.payment_url ?? `/orders/${res.order_code}`, window.location.href);
      // Our own order page opens without reloading the whole site; a gateway page needs a real visit.
      if (url.origin === window.location.origin) router.push(url.pathname);
      else window.location.href = url.href;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        const taken = (err.body.taken as string[] | undefined)?.join(", ");
        setError(taken ? `${err.message}: ${taken}. Silakan pilih kursi lain.` : err.message);
        setSelected(new Set());
        setStep("seats");
        load();
      } else setError((err as Error).message);
      setBusy(false);
    }
  }

  if (!show) {
    return (
      <div className="container page">
        {error ? <div className="alert error">{error}</div> : <div className="skeleton" style={{ height: 420 }} />}
      </div>
    );
  }

  const summary = (
    <aside className="card summary">
      <div className="eyebrow">Ringkasan pesanan</div>
      {chosen.length === 0 ? (
        <p className="muted small" style={{ marginTop: "0.6rem" }}>Belum ada kursi dipilih. Ketuk kursi pada denah.</p>
      ) : (
        <>
          <div className="seat-pills" style={{ marginTop: "0.7rem" }}>
            {chosen.map((s) => <span key={s.id} className={`seat-pill${s.seat_class === "VIP" ? " vip" : ""}`}>{s.label}</span>)}
          </div>
          <div className="lines">
            {Object.entries(byClass).map(([cls, v]) => (
              <div className="line" key={cls}><span className="muted">{v.n} × {cls === "REGULAR" ? "Reguler" : cls}</span><span>{rupiah(v.sum)}</span></div>
            ))}
          </div>
        </>
      )}
      <div className="total"><span className="muted">Total</span><b>{rupiah(total)}</b></div>
      {step === "seats" ? (
        <button className="block" disabled={selected.size === 0} onClick={() => goTo("details")}>
          Lanjut isi data <Icon name="arrow" />
        </button>
      ) : (
        <button className="block" type="submit" form="buyer-form" disabled={busy || selected.size === 0}>
          {busy ? "Memproses…" : "Pesan & bayar"}
        </button>
      )}
      {config && (
        <div className="notice" style={{ marginTop: "0.8rem" }}>
          <Icon name="clock" size={15} />
          <span>Setelah menekan &quot;Pesan &amp; bayar&quot;, kursi ditahan {config.hold_minutes} menit untuk pembayaran. Maks. {config.max_seats_per_order} kursi per pesanan.</span>
        </div>
      )}
    </aside>
  );

  return (
    <div className="container page has-mobile-bar" ref={topRef} style={{ scrollMarginTop: 80 }}>
      <Link href="/#jadwal" className="backlink"><Icon name="back" size={15} /> Semua jadwal</Link>
      {/* production info: poster + synopsis, both edited in Admin > Konten */}
      <section className="card synopsis">
        <Poster title={show.event_title} url={show.poster_url} brand={config?.theater_name} date={show.starts_at} small />
        <div>
          <div className="eyebrow">Pesan tiket</div>
          <h1 style={{ fontSize: "clamp(1.5rem, 5vw, 2.2rem)", margin: "0.1rem 0 0.4rem" }}>{show.event_title}</h1>
          <div className="meta show-meta">
            <span><Icon name="calendar" size={13} />{longDate(show.starts_at)}</span>
            <span><Icon name="clock" size={13} />{timeOnly(show.starts_at)}</span>
            <span><Icon name="pin" size={13} />{show.venue_name}</span>
          </div>
        </div>
        {show.event_description && (
          <div className="syn-text">
            <p className={longSynopsis && !synopsisOpen ? "clamp" : ""}>{show.event_description}</p>
            {longSynopsis && (
                <button type="button" className="ghost sm" style={{ marginTop: "0.2rem" }} onClick={() => setSynopsisOpen(!synopsisOpen)}>
                  {synopsisOpen ? "Tutup sinopsis" : "Baca sinopsis lengkap"}
                </button>
              )}
          </div>
        )}
      </section>

      <Stepper current={step === "seats" ? 0 : 1} />
      {error && step === "details" && <div className="alert error" role="alert">{error}</div>}

      <div className="booking">
        {step === "seats" ? (
          <section className="card seatmap-wrap">
            <div className="card-title">
              <h3>Pilih kursi</h3>
              <span className="spacer" />
              <span className="muted small">{show.available} kursi tersedia</span>
            </div>
            {closed && <div className="notice" style={{ marginBottom: "0.8rem" }}><Icon name="info" size={15} /><span>Penjualan tiket untuk jadwal ini sudah ditutup. <Link href="/#jadwal">Lihat jadwal lain</Link></span></div>}
            {error && <div className="alert error" role="alert">{error}</div>}
            <SeatMap seats={show.seats} layout={show.layout} selected={selected} onSeatClick={toggle} flash={flash} live={live} />
            <p className="sr-only" aria-live="polite">{announce}</p>
          </section>
        ) : (
          <form className="card" id="buyer-form" onSubmit={submit}>
            <div className="card-title">
              <h3>Data pemesan</h3>
              <span className="spacer" />
              <button type="button" className="ghost sm" onClick={() => goTo("seats")}><Icon name="back" size={14} /> Ubah kursi</button>
            </div>
            <label>Nama lengkap
              <input required minLength={2} autoComplete="name" placeholder="Nama sesuai identitas" value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
            </label>
            <label>Email
              <input required type="email" autoComplete="email" inputMode="email" placeholder="nama@email.com" value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })} />
              <span className="hint">E-tiket ber-QR code dikirim ke alamat ini. Pastikan tidak salah ketik.</span>
            </label>
            <label>Nomor WhatsApp{config && !config.buyer_phone_required && " (opsional)"}
              <input required={config?.buyer_phone_required} type="tel" autoComplete="tel" inputMode="tel" pattern="[0-9+\-\s]*"
                placeholder="08xxxxxxxxxx" value={form.phone_wa} onChange={(e) => setForm({ ...form, phone_wa: e.target.value })} />
              <span className="hint">Dipakai panitia kalau perlu menghubungi Anda soal pesanan.</span>
            </label>
            {config?.form_extra_fields.map((f) => (
              <label key={f.key}>{f.label}{!f.required && " (opsional)"}
                <input required={f.required} value={extra[f.key] ?? ""} onChange={(e) => setExtra({ ...extra, [f.key]: e.target.value })} />
              </label>
            ))}
            <div className="notice">
              <Icon name="info" size={15} />
              <span>Dengan menekan &quot;Pesan &amp; bayar&quot;, Anda akan diarahkan ke halaman pembayaran. Pembayaran dicek otomatis, tidak perlu kirim bukti transfer.</span>
            </div>
          </form>
        )}
        {summary}
      </div>

      {/* sticky bar for phones: the summary card sits far below the seat map there */}
      <div className="mobile-bar">
        <div className="info">
          <span>{chosen.length ? `${chosen.length} kursi · ${chosen.map((s) => s.label).join(", ")}` : "Belum ada kursi dipilih"}</span>
          <b>{rupiah(total)}</b>
        </div>
        {step === "seats" ? (
          <button disabled={selected.size === 0} onClick={() => goTo("details")}>Lanjut <Icon name="arrow" /></button>
        ) : (
          <button type="submit" form="buyer-form" disabled={busy || selected.size === 0}>{busy ? "Memproses…" : "Pesan & bayar"}</button>
        )}
      </div>
    </div>
  );
}
