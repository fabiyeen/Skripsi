"use client";

import { useCallback, useEffect, useState } from "react";
import SeatMap from "@/components/SeatMap";
import { api, ApiError, dateTime, rupiah, type OrderCreated, type PublicConfig, type Seat, type ShowDetail } from "@/lib/api";

export default function ShowBooking({ showId }: { showId: string }) {
  const [show, setShow] = useState<ShowDetail | null>(null);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [form, setForm] = useState({ full_name: "", email: "", phone_wa: "" });
  const [extra, setExtra] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api<ShowDetail>(`/api/shows/${showId}`).then(setShow).catch((e) => setError(e.message));
  }, [showId]);

  useEffect(() => {
    load();
    api<PublicConfig>("/api/config").then(setConfig);
    const t = setInterval(load, 10000); // keep availability fresh
    return () => clearInterval(t);
  }, [load]);

  const toggle = (s: Seat) => {
    setError("");
    const next = new Set(selected);
    if (next.has(s.id)) next.delete(s.id);
    else if (config && next.size >= config.max_seats_per_order) {
      setError(`Maksimal ${config.max_seats_per_order} kursi per pesanan`);
      return;
    } else next.add(s.id);
    setSelected(next);
  };

  const chosen = show?.seats.filter((s) => selected.has(s.id)) ?? [];
  const total = chosen.reduce((sum, s) => sum + Number(s.price), 0);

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
      window.location.href = res.payment_url ?? `/orders/${res.order_code}`;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        const taken = (err.body.taken as string[] | undefined)?.join(", ");
        setError(`${err.message}${taken ? `: ${taken}` : ""}. Silakan pilih kursi lain.`);
        setSelected(new Set());
        load();
      } else setError((err as Error).message);
      setBusy(false);
    }
  }

  if (!show) return <p className="muted">{error || "Memuat…"}</p>;

  return (
    <>
      <h1 style={{ marginBottom: 0 }}>{show.event_title}</h1>
      <p className="muted">{dateTime(show.starts_at)} · {show.venue_name}</p>
      <div className="row">
        <div className="card" style={{ flex: "2 1 520px" }}>
          <SeatMap seats={show.seats} selected={selected} onSeatClick={toggle} />
        </div>
        <form className="card" style={{ flex: "1 1 280px" }} onSubmit={submit}>
          <h3 style={{ marginTop: 0 }}>Data pemesan</h3>
          <p className="muted">
            Kursi: {chosen.map((s) => s.label).join(", ") || "-"}
            <br />
            Total: <b>{rupiah(total)}</b>
          </p>
          <label>Nama lengkap
            <input required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          </label>
          <label>Email (e-tiket dikirim ke sini)
            <input required type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </label>
          <label>Nomor WhatsApp
            <input required={config?.buyer_phone_required} inputMode="tel" pattern="[0-9+\-\s]*" value={form.phone_wa}
              onChange={(e) => setForm({ ...form, phone_wa: e.target.value })} />
          </label>
          {config?.form_extra_fields.map((f) => (
            <label key={f.key}>{f.label}
              <input required={f.required} value={extra[f.key] ?? ""} onChange={(e) => setExtra({ ...extra, [f.key]: e.target.value })} />
            </label>
          ))}
          {error && <p className="error">{error}</p>}
          <button type="submit" disabled={busy || selected.size === 0}>
            {busy ? "Memproses…" : "Pesan & bayar"}
          </button>
          {config && (
            <p className="muted">Kursi ditahan {config.hold_minutes} menit selama pembayaran.</p>
          )}
        </form>
      </div>
    </>
  );
}
