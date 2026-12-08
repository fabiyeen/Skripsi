"use client";

import { useCallback, useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import SeatMap from "@/components/SeatMap";
import { api, API_URL, dateTime, getToken, rupiah, type AdminOrder, type AdminSeat } from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";

const STATUSES = ["", "PAID", "PENDING_PAYMENT", "EXPIRED", "REFUND_REQUIRED", "CANCELLED", "FAILED"];

export default function AdminShow({ showId }: { showId: string }) {
  const ready = useAdmin();
  const [seats, setSeats] = useState<AdminSeat[]>([]);
  const [orders, setOrders] = useState<AdminOrder[]>([]);
  const [filter, setFilter] = useState("");
  const [picked, setPicked] = useState<AdminSeat | null>(null);
  const [msg, setMsg] = useState("");

  const load = useCallback(() => {
    api<AdminSeat[]>(`/api/admin/shows/${showId}/seats`, { admin: true }).then(setSeats);
    api<AdminOrder[]>(`/api/admin/shows/${showId}/orders${filter ? `?status=${filter}` : ""}`, { admin: true }).then(setOrders);
  }, [showId, filter]);

  useEffect(() => {
    if (!ready) return;
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [ready, load]);

  async function downloadCsv() {
    const res = await fetch(`${API_URL}/api/admin/shows/${showId}/orders.csv`, { headers: { Authorization: `Bearer ${getToken()}` } });
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = `pembeli-${showId}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function act(o: AdminOrder, action: "cancel" | "resend-ticket") {
    if (action === "cancel") {
      const reason = window.prompt(`Batalkan ${o.order_code}? Kursi akan dilepas. Alasan:`);
      if (reason === null) return;
      await api(`/api/admin/orders/${o.id}/cancel`, { method: "POST", admin: true, body: JSON.stringify({ reason }) });
      setMsg(`${o.order_code} dibatalkan. Refund dilakukan manual.`);
    } else {
      await api(`/api/admin/orders/${o.id}/resend-ticket`, { method: "POST", admin: true });
      setMsg(`E-tiket ${o.order_code} dikirim ulang.`);
    }
    load();
  }

  if (!ready) return null;
  const booked = seats.filter((s) => s.status === "BOOKED").length;
  const revenue = orders.filter((o) => o.status === "PAID").reduce((sum, o) => sum + Number(o.total_amount), 0);

  return (
    <>
      <AdminNav />
      <h1>Peta kursi & data pembeli</h1>
      <p className="muted">{booked}/{seats.length} kursi terjual · pendapatan {rupiah(revenue)} · diperbarui otomatis tiap 10 detik</p>
      {msg && <p className="ok">{msg}</p>}
      <div className="row">
        <div className="card" style={{ flex: "2 1 520px" }}>
          <SeatMap seats={seats} admin onSeatClick={setPicked} checkedIn={(s) => s.checked_in} />
          <p className="muted" style={{ textAlign: "center" }}>Kursi bergaris hijau = sudah check-in. Klik kursi untuk melihat pemesan.</p>
        </div>
        <div className="card" style={{ flex: "1 1 260px" }}>
          <h3 style={{ marginTop: 0 }}>Detail kursi</h3>
          {picked ? (
            <p>
              <b>{picked.label}</b> · {picked.seat_class} · {rupiah(picked.price)}<br />
              <span className={`badge ${picked.status}`}>{picked.status}</span><br />
              {picked.order_code && <>Pesanan {picked.order_code}<br />{picked.buyer_name}<br />{picked.buyer_email}<br />{picked.buyer_phone}</>}
            </p>
          ) : <p className="muted">Pilih kursi pada peta.</p>}
        </div>
      </div>
      <div className="card">
        <div className="row" style={{ alignItems: "center" }}>
          <h3 style={{ margin: 0 }}>Pesanan</h3>
          <select value={filter} onChange={(e) => setFilter(e.target.value)} style={{ width: "auto" }}>
            {STATUSES.map((s) => <option key={s} value={s}>{s || "Semua status"}</option>)}
          </select>
          <span style={{ flex: 1 }} />
          <button className="secondary" onClick={downloadCsv}>Unduh CSV</button>
        </div>
        <table style={{ marginTop: "0.8rem" }}>
          <thead><tr><th>Kode</th><th>Status</th><th>Pembeli</th><th>Kursi</th><th>Total</th><th>Dipesan</th><th>Tiket terkirim</th><th></th></tr></thead>
          <tbody>
            {orders.map((o) => (
              <tr key={o.id}>
                <td>{o.order_code}</td>
                <td><span className={`badge ${o.status}`}>{o.status}</span></td>
                <td>{o.buyer_name}<br /><span className="muted">{o.buyer_email}<br />{o.buyer_phone}</span>
                  {Object.entries(o.extra_fields).map(([k, v]) => <div key={k} className="muted">{k}: {v}</div>)}</td>
                <td>{o.seats.join(", ")}</td>
                <td>{rupiah(o.total_amount)}</td>
                <td>{dateTime(o.created_at)}</td>
                <td>{dateTime(o.ticket_sent_at)}</td>
                <td>
                  {o.status === "PAID" && <button className="secondary" onClick={() => act(o, "resend-ticket")}>Kirim ulang</button>}{" "}
                  {["PAID", "PENDING_PAYMENT", "REFUND_REQUIRED"].includes(o.status) && <button className="secondary" onClick={() => act(o, "cancel")}>Batalkan</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
