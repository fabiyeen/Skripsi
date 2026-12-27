"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import AdminNav from "@/components/AdminNav";
import Icon from "@/components/Icon";
import SeatMap from "@/components/SeatMap";
import { api, API_URL, dateTime, getToken, longDate, rupiah, timeOnly, type AdminOrder, type AdminSeat, type ShowDetail, type ShowSummary } from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";
import { useLiveSeats, useVisibleInterval } from "@/lib/useLiveSeats";

const STATUSES: Record<string, string> = {
  "": "Semua status", PAID: "Lunas", PENDING_PAYMENT: "Menunggu bayar", EXPIRED: "Kedaluwarsa",
  REFUND_REQUIRED: "Perlu refund", CANCELLED: "Dibatalkan", FAILED: "Gagal",
};
const SEAT_STATUS: Record<string, string> = { AVAILABLE: "Tersedia", HELD: "Ditahan", BOOKED: "Terjual" };

/** Who of this order came to the show, from the tickets scanned at the door. */
function attendance(o: AdminOrder) {
  if (o.status !== "PAID") return "-";
  if (o.checked_in_count >= o.seat_count) return <span className="ok">Hadir {o.checked_in_count}/{o.seat_count}</span>;
  if (o.checked_in_count > 0) return `Hadir ${o.checked_in_count}/${o.seat_count}`;
  return o.check_in_closed ? <span className="error">Tidak hadir</span> : <span className="muted">Belum datang</span>;
}

export default function AdminShow({ showId }: { showId: string }) {
  const ready = useAdmin();
  const [show, setShow] = useState<ShowSummary | null>(null);
  const [seats, setSeats] = useState<AdminSeat[]>([]);
  const [layout, setLayout] = useState<ShowDetail["layout"]>(null);
  const [orders, setOrders] = useState<AdminOrder[]>([]);
  const [filter, setFilter] = useState("");
  const [query, setQuery] = useState("");
  const [pickedId, setPickedId] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const [offline, setOffline] = useState(false);

  const load = useCallback(() => {
    // all orders, filtered below: the totals on top must not change with the filter
    Promise.all([
      api<AdminSeat[]>(`/api/admin/shows/${showId}/seats`, { admin: true }).then(setSeats),
      api<AdminOrder[]>(`/api/admin/shows/${showId}/orders`, { admin: true }).then(setOrders),
    ]).then(() => setOffline(false)).catch(() => setOffline(true));
  }, [showId]);

  useEffect(() => {
    if (!ready) return;
    api<{ layout: ShowDetail["layout"] }>(`/api/admin/shows/${showId}/classes`, { admin: true }).then((d) => setLayout(d.layout)).catch(() => {});
    api<ShowSummary[]>("/api/admin/shows", { admin: true }).then((all) => setShow(all.find((s) => s.id === showId) ?? null)).catch(() => {});
    load();
  }, [ready, load, showId]);

  // Live: when any seat changes (someone holds, pays, or a hold runs out), reload the
  // seats and orders, so the committee sees sales come in during the demo/on the day.
  const reloadTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const live = useLiveSeats(ready ? showId : null, (u) => {
    if (u.full && seats.length === 0) return; // first snapshot: load() is already running
    if (reloadTimer.current) clearTimeout(reloadTimer.current);
    reloadTimer.current = setTimeout(load, 300); // a burst of changes = one reload
  }, load);

  // The e-ticket goes out a moment after the seat turns "terjual", and that does not
  // change a seat, so the live feed alone would leave "Tiket terkirim" empty.
  useVisibleInterval(load, 10000, ready);

  async function downloadCsv() {
    setMsg("");
    alertError("");
    const res = await fetch(`${API_URL}/api/admin/shows/${showId}/orders.csv`, { headers: { Authorization: `Bearer ${getToken()}` } }).catch(() => null);
    if (!res?.ok) { alertError("CSV gagal diunduh. Muat ulang halaman lalu coba lagi."); return; }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = `pembeli-${showId}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  // Cancelling asks for a reason in an in-page dialog (window.prompt is easy to miss on phones).
  const [cancelling, setCancelling] = useState<AdminOrder | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, alertError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (cancelling) dialog.current?.showModal();
    else dialog.current?.close();
  }, [cancelling]);

  async function act(o: AdminOrder, action: "cancel" | "resend-ticket") {
    setBusy(true);
    setMsg("");
    alertError("");
    try {
      if (action === "cancel") {
        await api(`/api/admin/orders/${o.id}/cancel`, { method: "POST", admin: true, body: JSON.stringify({ reason }) });
        setMsg(`${o.order_code} dibatalkan. Kursi sudah dilepas; refund dilakukan manual.`);
        setCancelling(null);
      } else {
        await api(`/api/admin/orders/${o.id}/resend-ticket`, { method: "POST", admin: true });
        setMsg(`E-tiket ${o.order_code} sedang dikirim ulang ke ${o.buyer_email}.`);
      }
      load();
    } catch (e) {
      alertError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!ready) return null;
  const picked = seats.find((s) => s.id === pickedId) ?? null;
  const booked = seats.filter((s) => s.status === "BOOKED").length;
  const held = seats.filter((s) => s.status === "HELD").length;
  const checked = seats.filter((s) => s.checked_in).length;
  const revenue = orders.filter((o) => o.status === "PAID").reduce((sum, o) => sum + Number(o.total_amount), 0);
  const q = query.trim().toLowerCase();
  const inFilter = filter ? orders.filter((o) => o.status === filter) : orders;
  const shown = q
    ? inFilter.filter((o) => [o.order_code, o.buyer_name, o.buyer_email, o.buyer_phone ?? "", o.seats.join(" ")].join(" ").toLowerCase().includes(q))
    : inFilter;

  return (
    <>
      <AdminNav />
      <div className="container page">
        <Link href="/admin" className="backlink" style={{ marginTop: "1rem" }}><Icon name="back" size={15} /> Dasbor</Link>
        <div className="page-head" style={{ marginTop: "0.2rem" }}>
          <div>
            <div className="eyebrow">{show ? `${longDate(show.starts_at)} · ${timeOnly(show.starts_at)}` : "Jadwal"}</div>
            <h1>{show?.event_title ?? "Peta kursi & pembeli"}</h1>
          </div>
          <span className="spacer" />
          {show && <span className={`badge ${show.status}`}>{({ DRAFT: "Draf", ON_SALE: "Dijual", CLOSED: "Ditutup" } as Record<string, string>)[show.status] ?? show.status}</span>}
        </div>

        <div className="stats">
          <div className="stat-card"><div className="k">Terjual</div><div className="v gold">{booked}<span className="muted" style={{ fontSize: "1rem" }}>/{seats.length}</span></div><div className="s">{held} sedang ditahan</div></div>
          <div className="stat-card"><div className="k">Pendapatan</div><div className="v">{rupiah(revenue)}</div><div className="s">dari pesanan lunas</div></div>
          <div className="stat-card"><div className="k">Sudah check-in</div><div className="v">{checked}</div><div className="s">dari {booked} penonton</div></div>
          <div className="stat-card"><div className="k">Pesanan</div><div className="v">{orders.length}</div><div className="s">{orders.filter((o) => o.status === "PAID").length} lunas</div></div>
        </div>

        {offline && <div className="alert error" role="alert">Data belum bisa diperbarui. Cek koneksi; halaman ini mencoba lagi sendiri.</div>}
        {msg && <div className="alert ok" role="status">{msg}</div>}
        {err && !cancelling && <div className="alert error" role="alert">{err}</div>}

        <div className="booking">
          <section className="card seatmap-wrap">
            <div className="card-title"><h3>Peta kursi</h3><span className="spacer" /></div>
            <SeatMap live={live} seats={seats} layout={layout} admin onSeatClick={(s) => setPickedId(s.id)} checkedIn={(s) => s.checked_in} pickedId={pickedId ?? undefined} />
          </section>
          <aside className="card summary seat-detail">
            <div className="eyebrow">Detail kursi</div>
            {picked ? (
              <>
                <div className="row" style={{ alignItems: "center", marginTop: "0.6rem" }}>
                  <span className="big">{picked.label}</span>
                  <span className="spacer" />
                  <span className={`badge ${picked.status}`}>{SEAT_STATUS[picked.status]}</span>
                </div>
                <div className="muted small">{picked.seat_class} · {rupiah(picked.price)}</div>
                {picked.order_code ? (
                  <div className="who">
                    <div className="mono" style={{ fontWeight: 700 }}>{picked.order_code}</div>
                    <div>{picked.buyer_name}</div>
                    <div className="muted">{picked.buyer_email}</div>
                    {picked.buyer_phone && <div className="muted">{picked.buyer_phone}</div>}
                    {picked.checked_in && <div className="ok" style={{ marginTop: "0.4rem" }}><Icon name="check" size={13} /> Sudah check-in</div>}
                    {picked.buyer_phone && (
                      <a className="btn secondary sm" style={{ marginTop: "0.6rem" }} target="_blank" rel="noreferrer"
                        href={`https://wa.me/${picked.buyer_phone.replace(/\D/g, "").replace(/^0/, "62")}`}>
                        <Icon name="chat" size={13} /> Chat WhatsApp
                      </a>
                    )}
                  </div>
                ) : <p className="muted small" style={{ marginTop: "0.6rem" }}>Belum ada pemesan.</p>}
              </>
            ) : <p className="muted small" style={{ marginTop: "0.6rem" }}>Ketuk kursi pada peta untuk melihat siapa pemesannya.</p>}
          </aside>
        </div>

        <section className="card">
          <div className="card-title">
            <h3>Pesanan</h3>
            <span className="spacer" />
            <button className="secondary sm" onClick={downloadCsv}><Icon name="download" size={14} /> Unduh CSV</button>
          </div>
          <div className="row" style={{ gap: "0.6rem", marginBottom: "0.8rem" }}>
            <input placeholder="Cari kode, nama, email, kursi…" value={query} onChange={(e) => setQuery(e.target.value)} style={{ flex: "2 1 220px", margin: 0 }} aria-label="Cari pesanan" />
            <select value={filter} onChange={(e) => setFilter(e.target.value)} style={{ flex: "1 1 160px", margin: 0 }} aria-label="Filter status">
              {Object.entries(STATUSES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </div>
          {shown.length === 0 ? <p className="muted">Tidak ada pesanan.</p> : (
            <div className="table-wrap">
              <table className="responsive">
                <thead><tr><th>Kode</th><th>Status</th><th>Pembeli</th><th>Kursi</th><th>Total</th><th>Dipesan</th><th>Tiket terkirim</th><th>Kehadiran</th><th></th></tr></thead>
                <tbody>
                  {shown.map((o) => (
                    <tr key={o.id}>
                      <td data-label="Kode" className="mono">{o.order_code}</td>
                      <td data-label="Status"><span className={`badge ${o.status}`}>{STATUSES[o.status] ?? o.status}</span></td>
                      <td data-label="Pembeli"><div>{o.buyer_name}<div className="muted small">{o.buyer_email}<br />{o.buyer_phone}</div>
                        {Object.entries(o.extra_fields).map(([k, v]) => <div key={k} className="muted tiny">{k}: {v}</div>)}</div></td>
                      <td data-label="Kursi"><div><div className="muted tiny">{o.seat_count} kursi</div><div className="seat-pills" style={{ minWidth: "8.5rem" }}>{o.seats.map((s) => <span className="seat-pill" key={s}>{s}</span>)}</div></div></td>
                      <td data-label="Total">{rupiah(o.total_amount)}</td>
                      <td data-label="Dipesan" className="small">{dateTime(o.created_at)}</td>
                      <td data-label="Tiket" className="small">{o.ticket_status === "FAILED" ? <span className="error">Gagal terkirim. Cek alamat email, lalu Kirim ulang.</span>
                        : o.ticket_status === "SENDING" ? <span className="muted">Sedang dikirim…</span> : dateTime(o.ticket_sent_at)}</td>
                      <td data-label="Kehadiran" className="small">{attendance(o)}</td>
                      <td data-label="">
                        <div className="row" style={{ gap: "0.4rem", flexWrap: "nowrap" }}>
                          {o.status === "PAID" && <button className="secondary sm" disabled={busy} onClick={() => act(o, "resend-ticket")}>Kirim ulang</button>}
                          {["PAID", "PENDING_PAYMENT", "REFUND_REQUIRED"].includes(o.status) && <button className="danger sm" onClick={() => { setReason(""); alertError(""); setCancelling(o); }}>Batalkan</button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      <dialog ref={dialog} className="modal" onClose={() => setCancelling(null)} aria-labelledby="cancel-title">
        {cancelling && (
          <form method="dialog" onSubmit={(e) => { e.preventDefault(); act(cancelling, "cancel"); }}>
            <h3 id="cancel-title">Batalkan pesanan {cancelling.order_code}?</h3>
            <p className="muted small">
              {cancelling.buyer_name} · kursi {cancelling.seats.join(", ")}. Kursinya langsung dilepas dan bisa dibeli orang lain.
              {cancelling.status === "PAID" && " Pesanan ini sudah dibayar: kembalikan uangnya secara manual."}
            </p>
            <label>Alasan (dicatat di log)
              <input autoFocus required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="mis. pembeli minta batal" />
            </label>
            {err && <div className="alert error" role="alert">{err}</div>}
            <div className="form-actions" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="secondary" onClick={() => setCancelling(null)}>Jangan batalkan</button>
              <button type="submit" className="danger" disabled={busy}>{busy ? "Membatalkan…" : "Batalkan pesanan"}</button>
            </div>
          </form>
        )}
      </dialog>
    </>
  );
}
