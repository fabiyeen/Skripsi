"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import AdminNav from "@/components/AdminNav";
import Icon from "@/components/Icon";
import { api, dateTime, longDate, timeOnly, type AdminEvent, type ShowSummary } from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";
import { useVisibleInterval } from "@/lib/useLiveSeats";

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
const STATUS_LABEL: Record<string, string> = { DRAFT: "Draf", ON_SALE: "Dijual", CLOSED: "Ditutup" };

const sec = (v: number | null | undefined) => (v == null ? "-" : `${v.toFixed(2)} dtk`);
const EVENT_KEY = "admin_metric_event";
const P95_TARGET = 5; // seconds; metric 1 target in the thesis

export default function AdminHome() {
  const ready = useAdmin();
  const [shows, setShows] = useState<ShowSummary[]>([]);
  const [events, setEvents] = useState<AdminEvent[]>([]);
  const [eventId, setEventId] = useState("");
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [entries, setEntries] = useState<TimeEntry[]>([]);
  const [entry, setEntry] = useState({ category: "PREPARATION", minutes: "", note: "" });
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  const loadShows = useCallback(() => api<ShowSummary[]>("/api/admin/shows", { admin: true }).then((s) => {
    setShows(s);
    setUpdatedAt(new Date());
  }).catch(() => {}), []);
  // Every production, newest first, also one without a schedule yet: preparation time is
  // logged before the first schedule exists. The last chosen one is remembered, so time
  // is not logged to another production by accident after a reload.
  const loadEvents = useCallback(() => api<AdminEvent[]>("/api/admin/events", { admin: true }).then((evs) => {
    setEvents(evs);
    const saved = localStorage.getItem(EVENT_KEY);
    setEventId((cur) => cur || (evs.some((e) => e.id === saved) ? saved! : evs[0]?.id ?? ""));
  }).catch(() => {}), []);

  useEffect(() => {
    if (ready) { loadShows(); loadEvents(); }
  }, [ready, loadShows, loadEvents]);

  // an answer for a production that is no longer the chosen one is dropped
  const current = useRef("");
  const loadMetrics = (ev: string) => {
    api<Metrics>(`/api/admin/metrics?event_id=${ev}`, { admin: true }).then((m) => { if (current.current === ev) setMetrics(m); }).catch(() => {});
    api<TimeEntry[]>(`/api/admin/time-entries?event_id=${ev}`, { admin: true }).then((t) => { if (current.current === ev) setEntries(t); }).catch(() => {});
  };
  useEffect(() => { current.current = eventId; if (eventId) loadMetrics(eventId); }, [eventId]);
  // refresh every 10 s while the tab is open; paused in the background
  useVisibleInterval(() => { loadShows(); if (eventId) loadMetrics(eventId); }, 10000, ready);

  function chooseEvent(id: string) {
    localStorage.setItem(EVENT_KEY, id);
    setEventId(id);
  }

  async function deleteEntry(e: TimeEntry) {
    if (!window.confirm(`Hapus catatan ${CATEGORIES[e.category] ?? e.category}, ${e.minutes} menit?`)) return;
    setError("");
    try {
      await api(`/api/admin/time-entries/${e.id}`, { method: "DELETE", admin: true });
    } catch (err) { setError((err as Error).message); }
    loadMetrics(eventId);
  }

  const [statusError, setStatusError] = useState("");
  async function setStatus(id: string, status: string) {
    setStatusError("");
    try {
      await api(`/api/admin/shows/${id}/status`, { method: "POST", admin: true, body: JSON.stringify({ status }) });
    } catch (e) { setStatusError((e as Error).message); }
    loadShows();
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
  const pt = metrics?.processing_time;
  const ah = metrics?.admin_hours;
  const sum = (k: "available" | "held" | "booked") => shows.reduce((n, s) => n + s[k], 0);
  const onSale = shows.filter((s) => s.status === "ON_SALE").length;
  const totalSeats = sum("available") + sum("held") + sum("booked");

  return (
    <>
      <AdminNav />
      <div className="container page">
        <div className="page-head">
          <div>
            <div className="eyebrow">Dasbor</div>
            <h1>Ringkasan penjualan</h1>
          </div>
          <span className="spacer" />
          <span className="live-badge live" title="Angka diperbarui sendiri tiap 10 detik"><i aria-hidden="true" />
            {updatedAt ? `Diperbarui ${updatedAt.toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}` : "Memuat…"}</span>
        </div>

        <div className="stats">
          <div className="stat-card"><div className="k">Kursi terjual</div><div className="v gold">{sum("booked")}</div><div className="s">dari {totalSeats} kursi</div></div>
          <div className="stat-card"><div className="k">Sedang ditahan</div><div className="v">{sum("held")}</div><div className="s">menunggu pembayaran</div></div>
          <div className="stat-card"><div className="k">Masih tersedia</div><div className="v">{sum("available")}</div><div className="s">di semua jadwal</div></div>
          <div className="stat-card"><div className="k">Jadwal dijual</div><div className="v">{onSale}</div><div className="s">dari {shows.length} jadwal</div></div>
        </div>

        <section className="card">
          <div className="card-title"><h3>Jadwal pentas</h3></div>
          {statusError && <div className="alert error" role="alert">{statusError}</div>}
          {shows.length === 0 && <p className="muted">Belum ada jadwal.</p>}
          <div className="show-cards">
            {shows.map((s) => {
              const total = s.available + s.held + s.booked || 1;
              return (
                <div className="show-card" key={s.id}>
                  <div className="top">
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <h4>{s.event_title}</h4>
                      <div className="muted small">{longDate(s.starts_at)} · {timeOnly(s.starts_at)}</div>
                    </div>
                    <span className={`badge ${s.status}`}>{STATUS_LABEL[s.status] ?? s.status}</span>
                  </div>
                  <div>
                    <div className="occ" title={`${s.booked} terjual, ${s.held} ditahan, ${s.available} tersedia`}>
                      <span className="b" style={{ width: `${(s.booked / total) * 100}%` }} />
                      <span className="h" style={{ width: `${(s.held / total) * 100}%` }} />
                    </div>
                    <div className="occ-legend" style={{ marginTop: "0.45rem" }}>
                      <span><i style={{ background: "var(--gold)" }} />{s.booked} terjual</span>
                      <span><i style={{ background: "var(--warn)" }} />{s.held} ditahan</span>
                      <span><i style={{ background: "var(--seat-av-line)" }} />{s.available} tersedia</span>
                    </div>
                  </div>
                  <div className="row" style={{ alignItems: "center", gap: "0.6rem" }}>
                    <label style={{ margin: 0, display: "flex", alignItems: "center", gap: "0.5rem" }}>
                      <span className="tiny">Status</span>
                      <select className="inline" value={s.status} onChange={(e) => setStatus(s.id, e.target.value)}>
                        {["DRAFT", "ON_SALE", "CLOSED"].map((x) => <option key={x} value={x}>{STATUS_LABEL[x]}</option>)}
                      </select>
                    </label>
                    <span className="spacer" />
                    <Link className="btn secondary sm" href={`/admin/shows/${s.id}`}>Kursi & pembeli <Icon name="arrow" size={14} /></Link>
                  </div>
                </div>
              );
            })}
          </div>
          <p className="muted tiny" style={{ marginTop: "0.9rem", marginBottom: 0 }}>Produksi, jadwal, harga, poster dan gedung baru diatur di menu <Link href="/admin/cms">Konten</Link>.</p>
        </section>

        <section className="card">
          <div className="card-title">
            <h3>Metrik skripsi</h3>
            <span className="spacer" />
            <select className="inline" value={eventId} onChange={(e) => chooseEvent(e.target.value)} aria-label="Produksi">
              {events.map((e) => <option key={e.id} value={e.id}>{e.title}</option>)}
            </select>
          </div>
          <div className="grid">
            <div className="metric">
              <div className="eyebrow">Metrik 1 · waktu proses pesanan</div>
              <div className="muted tiny">Pembayaran terverifikasi sampai e-tiket terkirim</div>
              <div className="v">P95 {sec(pt?.p95)}</div>
              {pt?.p95 != null && (
                <span className={`target ${pt.p95 <= P95_TARGET ? "ok" : "no"}`}>
                  <Icon name={pt.p95 <= P95_TARGET ? "check" : "x"} size={12} /> target ≤ {P95_TARGET} dtk
                </span>
              )}
              <div className="muted small" style={{ marginTop: "0.5rem" }}>
                n = {pt?.count ?? 0} · rata-rata {sec(pt?.mean)} · maks {sec(pt?.max)} · &lt;5 dtk: {pt?.under_5s_pct?.toFixed(0) ?? "-"}%
              </div>
            </div>
            <div className="metric">
              <div className="eyebrow">Metrik 2 · jam kerja admin</div>
              <div className="muted tiny">Total waktu kerja manual untuk produksi ini</div>
              <div className="v">{ah?.total_hours ?? 0} jam</div>
              <div className="muted small">{ah?.paid_orders ?? 0} pesanan lunas · {ah?.orders_with_admin_action ?? 0} butuh tindakan admin</div>
            </div>
          </div>

          <h4 style={{ marginTop: "1.5rem" }}>Catat waktu kerja manual{events.length > 1 && <span className="muted small"> · untuk {events.find((e) => e.id === eventId)?.title}</span>}</h4>
          <form className="row" onSubmit={addEntry} style={{ alignItems: "flex-end", gap: "0.75rem" }}>
            <label style={{ flex: "2 1 220px", marginBottom: 0 }}>Kategori
              <select value={entry.category} onChange={(e) => setEntry({ ...entry, category: e.target.value })}>
                {Object.entries(CATEGORIES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label style={{ flex: "1 1 90px", marginBottom: 0 }}>Menit
              <input type="number" min={1} required inputMode="numeric" value={entry.minutes} onChange={(e) => setEntry({ ...entry, minutes: e.target.value })} />
            </label>
            <label style={{ flex: "3 1 220px", marginBottom: 0 }}>Catatan
              <input value={entry.note} placeholder="mis. membalas DM soal harga" onChange={(e) => setEntry({ ...entry, note: e.target.value })} />
            </label>
            <button type="submit">Simpan</button>
          </form>
          {error && <div className="alert error" style={{ marginTop: "0.8rem" }}>{error}</div>}
          {entries.length > 0 && (
            <div className="table-wrap" style={{ marginTop: "1rem" }}>
              <table className="responsive">
                <thead><tr><th>Tanggal</th><th>Kategori</th><th>Menit</th><th>Catatan</th><th>Admin</th><th></th></tr></thead>
                <tbody>
                  {entries.map((e) => (
                    <tr key={e.id}>
                      <td data-label="Tanggal">{dateTime(e.worked_on)}</td>
                      <td data-label="Kategori">{CATEGORIES[e.category] ?? e.category}</td>
                      <td data-label="Menit">{e.minutes}</td>
                      <td data-label="Catatan">{e.note}</td>
                      <td data-label="Admin" className="muted">{e.admin_email}</td>
                      <td data-label=""><button type="button" className="ghost sm" aria-label={`Hapus catatan ${e.minutes} menit`} title="Hapus catatan" onClick={() => deleteEntry(e)}><Icon name="trash" size={14} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
