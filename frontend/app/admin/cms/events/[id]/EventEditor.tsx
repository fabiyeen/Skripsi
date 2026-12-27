"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import Icon from "@/components/Icon";
import ImagePicker from "@/components/ImagePicker";
import {
  api, fromLocalInput, longDate, rupiah, timeOnly, toLocalInput,
  type AdminShowDetail, type SiteContent, type Venue,
} from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";

interface EventDetail { id: string; title: string; description: string | null; poster_url: string | null; shows: AdminShowDetail[] }

const CLASS_LABEL = (c: string) => (c === "REGULAR" ? "Reguler" : c);
const STATUS_LABEL: Record<string, string> = { DRAFT: "Draf (belum tampil)", ON_SALE: "Dijual", CLOSED: "Ditutup" };

/** Admin > Konten > one production: details + poster, schedules, prices per schedule. */
export default function EventEditor({ eventId }: { eventId: string }) {
  const ready = useAdmin();
  const router = useRouter();
  const [ev, setEv] = useState<EventDetail | null>(null);
  const [form, setForm] = useState({ title: "", description: "" });
  const [venues, setVenues] = useState<Venue[]>([]);
  const [defaults, setDefaults] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => api<EventDetail>(`/api/admin/events/${eventId}`, { admin: true }).then((d) => {
    setEv(d);
    return d;
  }).catch((e) => setError(e.message)), [eventId]);

  useEffect(() => {
    if (!ready) return;
    load().then((d) => d && setForm({ title: d.title, description: d.description ?? "" }));
    api<Venue[]>("/api/admin/venues", { admin: true }).then(setVenues);
    api<SiteContent>("/api/admin/site", { admin: true }).then((s) => setDefaults(s.default_seat_prices));
  }, [ready, load]);

  const say = (ok: boolean, text: string) => setMsg({ ok, text });

  async function patchEvent(body: Record<string, unknown>, text: string) {
    try {
      await api(`/api/admin/events/${eventId}`, { method: "PATCH", admin: true, body: JSON.stringify(body) });
      await load();
      say(true, text);
    } catch (e) { say(false, (e as Error).message); }
  }

  async function deleteEvent() {
    if (!window.confirm(`Hapus produksi "${ev?.title}"? Ini tidak bisa dibatalkan.`)) return;
    try {
      await api(`/api/admin/events/${eventId}`, { method: "DELETE", admin: true });
      router.push("/admin/cms");
    } catch (e) { say(false, (e as Error).message); }
  }

  if (!ready) return null;
  if (!ev) return (<><AdminNav /><div className="container page">{error ? <div className="alert error">{error}</div> : <div className="skeleton" style={{ height: 300 }} />}</div></>);

  return (
    <>
      <AdminNav />
      <div className="container page">
        <Link href="/admin/cms" className="backlink" style={{ marginTop: "1rem" }}><Icon name="back" size={15} /> Konten</Link>
        <div className="page-head" style={{ marginTop: "0.2rem" }}>
          <div>
            <div className="eyebrow">Produksi</div>
            <h1>{ev.title}</h1>
          </div>
        </div>
        {msg && <div className={`alert ${msg.ok ? "ok" : "error"}`} role="status">{msg.text}</div>}

        {/* ---------- details: title, synopsis, poster ---------- */}
        <section className="card">
          <div className="card-title"><h3>Info & poster</h3><span className="spacer" /><span className="muted small">Tampil di beranda dan saat pembeli memilih kursi</span></div>
          <div className="row" style={{ gap: "1.5rem" }}>
            <div style={{ flex: "0 0 auto" }}>
              <div className="small muted" style={{ marginBottom: "0.4rem" }}>Poster</div>
              <ImagePicker value={ev.poster_url} hint="Tegak (potret), mis. 1080×1620 px."
                onChange={(url) => patchEvent({ poster_url: url }, url ? "Poster diganti." : "Poster dihapus.")} />
            </div>
            <form style={{ flex: "1 1 320px" }} onSubmit={(e) => { e.preventDefault(); patchEvent({ title: form.title, description: form.description }, "Info produksi disimpan."); }}>
              <label>Judul
                <input required maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
              </label>
              <label>Sinopsis
                <textarea rows={7} maxLength={5000} value={form.description} placeholder="Cerita singkat pentas ini, 2-4 paragraf pendek."
                  onChange={(e) => setForm({ ...form, description: e.target.value })} />
                <span className="hint">{form.description.length}/5000 karakter. Baris baru tetap tampil sebagai baris baru.</span>
              </label>
              <div className="form-actions">
                <button type="submit">Simpan info</button>
                {ev.shows.length === 0 && <button type="button" className="danger sm" onClick={deleteEvent}><Icon name="trash" size={14} /> Hapus produksi</button>}
              </div>
            </form>
          </div>
        </section>

        {/* ---------- schedules ---------- */}
        <section className="card">
          <div className="card-title"><h3>Jadwal & harga</h3></div>
          <div className="notice" style={{ marginBottom: "1rem" }}>
            <Icon name="info" size={15} />
            <span>Harga baru berlaku untuk pembeli berikutnya. Pesanan yang sudah ditahan atau lunas tetap memakai harga lama.</span>
          </div>
          {ev.shows.length === 0 && <p className="muted">Belum ada jadwal.</p>}
          {ev.shows.map((sh) => <ShowEditor key={sh.id} show={sh} onChanged={load} say={say} />)}
          <NewShow eventId={eventId} venues={venues} defaults={defaults} onCreated={() => { load(); say(true, "Jadwal ditambahkan sebagai Draf. Ubah status ke Dijual kalau sudah siap."); }} say={say} />
        </section>
      </div>
    </>
  );
}

function ShowEditor({ show, onChanged, say }: { show: AdminShowDetail; onChanged: () => void; say: (ok: boolean, t: string) => void }) {
  const [startsAt, setStartsAt] = useState(toLocalInput(show.starts_at));
  const [prices, setPrices] = useState<Record<string, string>>(() => Object.fromEntries(show.prices.map((p) => [p.seat_class, String(Number(p.price))])));
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<unknown>, text: string) {
    setBusy(true);
    try { await fn(); onChanged(); say(true, text); } catch (e) { say(false, (e as Error).message); } finally { setBusy(false); }
  }

  const saveDate = () => run(() => api(`/api/admin/shows/${show.id}`, { method: "PATCH", admin: true, body: JSON.stringify({ starts_at: fromLocalInput(startsAt) }) }), "Tanggal jadwal disimpan.");
  const savePrices = () => run(() => api(`/api/admin/shows/${show.id}/prices`, {
    method: "PUT", admin: true, body: JSON.stringify({ prices: Object.fromEntries(Object.entries(prices).map(([k, v]) => [k, Number(v)])) }),
  }), "Harga disimpan.");
  const setStatus = (status: string) => run(() => api(`/api/admin/shows/${show.id}/status`, { method: "POST", admin: true, body: JSON.stringify({ status }) }), `Status: ${STATUS_LABEL[status]}.`);
  const remove = () => {
    if (!window.confirm(`Hapus jadwal ${longDate(show.starts_at)}?`)) return;
    run(() => api(`/api/admin/shows/${show.id}`, { method: "DELETE", admin: true }), "Jadwal dihapus.");
  };
  const priceChanged = show.prices.some((p) => String(Number(p.price)) !== prices[p.seat_class]);

  return (
    <div className="show-edit">
      <div className="card-title" style={{ marginBottom: "0.7rem" }}>
        <h4>{longDate(show.starts_at)} · {timeOnly(show.starts_at)}</h4>
        <span className={`badge ${show.status}`}>{STATUS_LABEL[show.status] ?? show.status}</span>
        <span className="spacer" />
        <span className="muted small">{show.venue_name} · {show.order_count} pesanan</span>
      </div>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label>Tanggal & jam (WIB)
          <input type="datetime-local" required value={startsAt} onChange={(e) => setStartsAt(e.target.value)} />
        </label>
        <button type="button" className="secondary sm" disabled={busy || startsAt === toLocalInput(show.starts_at)} onClick={saveDate}>Simpan tanggal</button>
        <label>Status
          <select value={show.status} disabled={busy} onChange={(e) => setStatus(e.target.value)}>
            {Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
      </div>
      {/* new key = fresh fields when the saved times change, e.g. after moving the show */}
      <ScanTimes key={show.check_in_opens_at + show.check_in_closes_at} show={show} busy={busy}
        save={(opens, closes) => run(() => api(`/api/admin/shows/${show.id}`, {
          method: "PATCH", admin: true, body: JSON.stringify({ check_in_opens_at: opens, check_in_closes_at: closes }),
        }), opens ? "Jam scan tiket disimpan." : "Jam scan tiket kembali ke bawaan.")} />
      <div className="price-grid" style={{ marginTop: "0.9rem" }}>
        {show.prices.map((p) => (
          <label key={p.seat_class}><i className="class-dot" style={{ background: p.color ?? "#3f7a5c" }} />{CLASS_LABEL(p.seat_class)} (Rp)
            <input type="number" min={1} step={1} inputMode="numeric" required value={prices[p.seat_class] ?? ""}
              onChange={(e) => setPrices({ ...prices, [p.seat_class]: e.target.value })} />
            <span className="hint">{p.seats} kursi · {p.sold_or_held} terjual/ditahan · sekarang {rupiah(p.price)}</span>
          </label>
        ))}
      </div>
      <div className="form-actions">
        <button type="button" className="sm" disabled={busy || !priceChanged || Object.values(prices).some((v) => !v || Number(v) <= 0)} onClick={savePrices}>Simpan harga</button>
        <Link className="btn secondary sm" href={`/admin/cms/shows/${show.id}/kelas`}><Icon name="seat" size={14} /> Kelas & kursi</Link>
        <Link className="btn ghost sm" href={`/admin/shows/${show.id}`}>Pembeli <Icon name="arrow" size={14} /></Link>
        <span className="spacer" />
        {show.order_count === 0 && <button type="button" className="danger sm" disabled={busy} onClick={remove}><Icon name="trash" size={14} /> Hapus jadwal</button>}
      </div>
    </div>
  );
}

/** From when until when the tickets of this show can be scanned at the door. */
function ScanTimes({ show, busy, save }: { show: AdminShowDetail; busy: boolean; save: (opens: string | null, closes: string | null) => void }) {
  const saved = { opens: toLocalInput(show.check_in_opens_at), closes: toLocalInput(show.check_in_closes_at) };
  const [opens, setOpens] = useState(saved.opens);
  const [closes, setCloses] = useState(saved.closes);
  const changed = opens !== saved.opens || closes !== saved.closes;
  return (
    <>
      <div className="row" style={{ alignItems: "flex-end", marginTop: "0.9rem" }}>
        <label>Scan tiket mulai (WIB)
          <input type="datetime-local" required value={opens} onChange={(e) => setOpens(e.target.value)} />
        </label>
        <label>Scan tiket selesai (WIB)
          <input type="datetime-local" required value={closes} onChange={(e) => setCloses(e.target.value)} />
        </label>
        <button type="button" className="secondary sm" disabled={busy || !changed || !opens || !closes} onClick={() => save(fromLocalInput(opens), fromLocalInput(closes))}>Simpan jam scan</button>
        {show.check_in_custom && <button type="button" className="ghost sm" disabled={busy} onClick={() => save(null, null)}>Pakai bawaan</button>}
      </div>
      <span className="hint">{show.check_in_custom ? "Jam scan khusus jadwal ini. Kalau tanggal pentas diubah, jam ini ikut bergeser." : "Bawaan, dihitung dari jam pentas. Ubah kalau jadwal ini perlu jam lain."} Email tiket yang sudah terkirim tetap menulis jam lama.</span>
    </>
  );
}

function NewShow({ eventId, venues, defaults, onCreated, say }: {
  eventId: string; venues: Venue[]; defaults: Record<string, string>; onCreated: () => void; say: (ok: boolean, t: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [venueId, setVenueId] = useState("");
  const [startsAt, setStartsAt] = useState("");
  const [prices, setPrices] = useState<Record<string, string>>({});
  const venue = venues.find((v) => v.id === (venueId || venues[0]?.id));

  // typed prices win; otherwise prefill with the default price for that seat class
  // same name ignoring case, and "REGULAR" = "Reguler" (the old default class name)
  const norm = (n: string) => (["regular", "reguler"].includes(n.trim().toLowerCase()) ? "reguler" : n.trim().toLowerCase());
  const defaultOf = (c: string) => defaults[c] ?? Object.entries(defaults).find(([k]) => norm(k) === norm(c))?.[1];
  // typed price, else the venue's default price for that class, else the site default
  const priceOf = (c: string) => {
    const d = venue?.class_prices?.[c] ?? defaultOf(c);
    return prices[c] ?? (d ? String(Number(d)) : "");
  };

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!venue) return;
    try {
      await api("/api/admin/shows", {
        method: "POST", admin: true,
        body: JSON.stringify({ event_id: eventId, venue_id: venue.id, starts_at: fromLocalInput(startsAt),
          prices: Object.fromEntries(venue.seat_classes.map((c) => [c, Number(priceOf(c))])) }),
      });
      setStartsAt("");
      setOpen(false);
      onCreated();
    } catch (err) { say(false, (err as Error).message); }
  }

  if (!open) return <button type="button" className="secondary" onClick={() => setOpen(true)}><Icon name="plus" /> Tambah jadwal</button>;
  if (venues.length === 0) return <p className="muted">Tambahkan gedung dulu di halaman <Link href="/admin/cms">Konten</Link>.</p>;

  return (
    <form className="show-edit" onSubmit={submit}>
      <div className="card-title" style={{ marginBottom: "0.7rem" }}><h4>Jadwal baru</h4></div>
      <div className="row">
        <label>Gedung
          <select value={venue?.id ?? ""} onChange={(e) => setVenueId(e.target.value)}>
            {venues.map((v) => <option key={v.id} value={v.id}>{v.name} ({v.seat_count} kursi)</option>)}
          </select>
        </label>
        <label>Tanggal & jam (WIB)
          <input type="datetime-local" required value={startsAt} onChange={(e) => setStartsAt(e.target.value)} />
        </label>
      </div>
      <div className="price-grid" style={{ marginTop: "0.9rem" }}>
        {venue?.seat_classes.map((c) => (
          <label key={c}><i className="class-dot" style={{ background: venue.class_colors?.[c] ?? "#3f7a5c" }} />{CLASS_LABEL(c)} (Rp)
            <input type="number" min={1} step={1} inputMode="numeric" required value={priceOf(c)} onChange={(e) => setPrices({ ...prices, [c]: e.target.value })} />
          </label>
        ))}
      </div>
      <div className="form-actions">
        <button type="submit">Simpan jadwal</button>
        <button type="button" className="ghost sm" onClick={() => setOpen(false)}>Batal</button>
      </div>
    </form>
  );
}
