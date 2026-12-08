"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api, dateTime, type ShowSummary } from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";

interface Metrics {
  processing_time: { count: number; mean: number | null; p50: number | null; p95: number | null; max: number | null; under_5s_pct: number | null };
  admin_hours?: { minutes_by_category: Record<string, number>; total_minutes: number; total_hours: number; paid_orders: number; orders_with_admin_action: number };
}
interface TimeEntry { id: string; category: string; minutes: number; note: string | null; worked_on: string; admin_email: string }

const CATEGORIES: Record<string, string> = {
  PREPARATION: "Persiapan (setup acara, kursi, harga)",
  ORDER_HANDLING: "Penanganan pesanan (CS, tanya-jawab)",
  EXCEPTION: "Pengecualian (refund, salah data)",
  RECAP: "Rekap & laporan",
  OTHER: "Lainnya",
};

const sec = (v: number | null | undefined) => (v == null ? "-" : `${v.toFixed(2)} dtk`);

export default function AdminHome() {
  const ready = useAdmin();
  const [shows, setShows] = useState<ShowSummary[]>([]);
  const [eventId, setEventId] = useState("");
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [entries, setEntries] = useState<TimeEntry[]>([]);
  const [entry, setEntry] = useState({ category: "PREPARATION", minutes: "", note: "" });
  const [error, setError] = useState("");

  useEffect(() => {
    if (!ready) return;
    api<ShowSummary[]>("/api/admin/shows", { admin: true }).then((s) => {
      setShows(s);
      if (s.length) setEventId((cur) => cur || s[0].event_id);
    });
  }, [ready]);

  const loadMetrics = (ev: string) => {
    api<Metrics>(`/api/admin/metrics?event_id=${ev}`, { admin: true }).then(setMetrics);
    api<TimeEntry[]>(`/api/admin/time-entries?event_id=${ev}`, { admin: true }).then(setEntries);
  };
  useEffect(() => { if (eventId) loadMetrics(eventId); }, [eventId]);

  async function setStatus(id: string, status: string) {
    await api(`/api/admin/shows/${id}/status`, { method: "POST", admin: true, body: JSON.stringify({ status }) });
    setShows(await api<ShowSummary[]>("/api/admin/shows", { admin: true }));
  }

  async function addEntry(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api("/api/admin/time-entries", {
        method: "POST", admin: true,
        body: JSON.stringify({ event_id: eventId, category: entry.category, minutes: Number(entry.minutes), note: entry.note || null }),
      });
      setEntry({ ...entry, minutes: "", note: "" });
      loadMetrics(eventId);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (!ready) return null;
  const events = [...new Map(shows.map((s) => [s.event_id, s.event_title])).entries()];
  const pt = metrics?.processing_time;
  const ah = metrics?.admin_hours;

  return (
    <>
      <AdminNav />
      <h1>Dasbor admin</h1>
      <div className="card">
        <h3 style={{ marginTop: 0 }}>Jadwal pentas</h3>
        <table>
          <thead><tr><th>Produksi</th><th>Jadwal</th><th>Status</th><th>Tersedia</th><th>Ditahan</th><th>Terjual</th><th></th></tr></thead>
          <tbody>
            {shows.map((s) => (
              <tr key={s.id}>
                <td>{s.event_title}</td>
                <td>{dateTime(s.starts_at)}</td>
                <td>
                  <select value={s.status} onChange={(e) => setStatus(s.id, e.target.value)} style={{ width: "auto" }}>
                    {["DRAFT", "ON_SALE", "CLOSED"].map((x) => <option key={x}>{x}</option>)}
                  </select>
                </td>
                <td>{s.available}</td><td>{s.held}</td><td>{s.booked}</td>
                <td><Link href={`/admin/shows/${s.id}`}>Peta kursi & pembeli →</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted">Produksi, venue dan jadwal baru dibuat lewat API (<code>/docs</code> di backend); form-nya menyusul.</p>
      </div>

      <div className="card">
        <div className="row" style={{ alignItems: "center" }}>
          <h3 style={{ margin: 0 }}>Metrik skripsi</h3>
          <select value={eventId} onChange={(e) => setEventId(e.target.value)} style={{ width: "auto" }}>
            {events.map(([id, title]) => <option key={id} value={id}>{title}</option>)}
          </select>
        </div>
        <div className="grid" style={{ marginTop: "1rem" }}>
          <div>
            <div className="muted">Metrik 1: waktu proses pesanan (bayar terverifikasi → e-tiket terkirim)</div>
            <div className="stat">P95 {sec(pt?.p95)}</div>
            <div className="muted">n = {pt?.count ?? 0} · rata-rata {sec(pt?.mean)} · maks {sec(pt?.max)} · &lt;5 dtk: {pt?.under_5s_pct?.toFixed(0) ?? "-"}%</div>
          </div>
          <div>
            <div className="muted">Metrik 2: jam kerja admin untuk produksi ini</div>
            <div className="stat">{ah?.total_hours ?? 0} jam</div>
            <div className="muted">{ah?.paid_orders ?? 0} pesanan lunas · {ah?.orders_with_admin_action ?? 0} butuh tindakan admin</div>
          </div>
        </div>
        <h4>Catat waktu kerja manual</h4>
        <form className="row" onSubmit={addEntry} style={{ alignItems: "flex-end" }}>
          <label style={{ flex: "2 1 220px" }}>Kategori
            <select value={entry.category} onChange={(e) => setEntry({ ...entry, category: e.target.value })}>
              {Object.entries(CATEGORIES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label style={{ flex: "1 1 90px" }}>Menit
            <input type="number" min={1} required value={entry.minutes} onChange={(e) => setEntry({ ...entry, minutes: e.target.value })} />
          </label>
          <label style={{ flex: "3 1 220px" }}>Catatan
            <input value={entry.note} onChange={(e) => setEntry({ ...entry, note: e.target.value })} />
          </label>
          <button type="submit" style={{ marginBottom: "0.7rem" }}>Simpan</button>
        </form>
        {error && <p className="error">{error}</p>}
        {entries.length > 0 && (
          <table>
            <thead><tr><th>Tanggal</th><th>Kategori</th><th>Menit</th><th>Catatan</th><th>Admin</th></tr></thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.id}><td>{dateTime(e.worked_on)}</td><td>{CATEGORIES[e.category] ?? e.category}</td><td>{e.minutes}</td><td>{e.note}</td><td>{e.admin_email}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
