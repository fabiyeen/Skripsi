"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import Icon from "@/components/Icon";
import ImagePicker from "@/components/ImagePicker";
import Poster from "@/components/Poster";
import { api, longDate, type AdminEvent, type SiteContent, type Venue } from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";

const CLASS_LABEL = (c: string) => (c === "REGULAR" ? "Reguler" : c);

/** Admin > Konten: productions list, website look (hero, logo, tagline, default prices), venues. */
export default function CmsHome() {
  const ready = useAdmin();
  const router = useRouter();
  const [events, setEvents] = useState<AdminEvent[] | null>(null);
  const [venues, setVenues] = useState<Venue[]>([]);
  const [site, setSite] = useState<SiteContent | null>(null);
  const [newTitle, setNewTitle] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(() => {
    api<AdminEvent[]>("/api/admin/events", { admin: true }).then(setEvents);
    api<Venue[]>("/api/admin/venues", { admin: true }).then(setVenues);
    api<SiteContent>("/api/admin/site", { admin: true }).then(setSite);
  }, []);
  useEffect(() => { if (ready) load(); }, [ready, load]);

  const say = (ok: boolean, text: string) => { setMsg({ ok, text }); window.scrollTo({ top: 0, behavior: "smooth" }); };

  async function createEvent(e: React.FormEvent) {
    e.preventDefault();
    try {
      const { id } = await api<{ id: string }>("/api/admin/events", { method: "POST", admin: true, body: JSON.stringify({ title: newTitle.trim() }) });
      router.push(`/admin/cms/events/${id}`);
    } catch (err) { say(false, (err as Error).message); }
  }

  async function saveSite(patch: Partial<Record<keyof SiteContent, unknown>>, text = "Tampilan situs disimpan.") {
    try {
      await api("/api/admin/site", { method: "PUT", admin: true, body: JSON.stringify(patch) });
      load();
      say(true, text);
    } catch (err) { say(false, (err as Error).message); }
  }

  if (!ready) return null;

  return (
    <>
      <AdminNav />
      <div className="container page">
        <div className="page-head">
          <div>
            <div className="eyebrow">Konten</div>
            <h1>Kelola pertunjukan & tampilan situs</h1>
          </div>
        </div>
        {msg && <div className={`alert ${msg.ok ? "ok" : "error"}`} role="status">{msg.text}</div>}

        {/* ---------- productions ---------- */}
        <section className="card">
          <div className="card-title"><h3>Produksi</h3><span className="spacer" /><span className="muted small">Judul, sinopsis, poster, jadwal dan harga</span></div>
          {events === null && <div className="skeleton" style={{ height: 80 }} />}
          {events?.length === 0 && <p className="muted">Belum ada produksi. Buat yang pertama di bawah.</p>}
          <div className="cms-list">
            {events?.map((ev) => {
              const next = ev.schedule?.[0];
              return (
                <div className="cms-item" key={ev.id}>
                  <Poster title={ev.title} url={ev.poster_url} small />
                  <div style={{ minWidth: 0 }}>
                    <h4>{ev.title}</h4>
                    <div className="muted small">
                      {ev.schedule?.length ? `${ev.schedule.length} jadwal · mulai ${longDate(next!.starts_at)}` : "Belum ada jadwal"}
                      {!ev.description && " · sinopsis kosong"}{!ev.poster_url && " · belum ada poster"}
                    </div>
                  </div>
                  <Link className="btn secondary sm" href={`/admin/cms/events/${ev.id}`}><Icon name="edit" size={14} /> Kelola</Link>
                </div>
              );
            })}
          </div>
          <form className="row" onSubmit={createEvent} style={{ alignItems: "flex-end", marginTop: "1rem" }}>
            <label style={{ flex: "1 1 260px", marginBottom: 0 }}>Produksi baru
              <input required maxLength={200} placeholder="mis. Suaka Hijau" value={newTitle} onChange={(e) => setNewTitle(e.target.value)} />
            </label>
            <button type="submit"><Icon name="plus" /> Buat produksi</button>
          </form>
        </section>

        {/* ---------- website look ---------- */}
        {site && <SiteForm site={site} onSave={saveSite} />}

        {/* ---------- venues ---------- */}
        <section className="card">
          <div className="card-title"><h3>Gedung & denah kursi</h3><span className="spacer" />
            <Link className="btn sm" href="/admin/cms/venues/baru"><Icon name="plus" size={14} /> Tambah gedung</Link></div>
          {venues.length === 0 && <p className="muted">Belum ada gedung. Tambahkan gedung lalu gambar denah kursinya.</p>}
          {venues.map((v) => (
            <div key={v.id} className="venue-row">
              <div style={{ minWidth: 0, flex: 1 }}>
                <b>{v.name}</b>
                <div className="muted small">
                  {v.seat_count} kursi · {v.show_count} jadwal{v.address ? ` · ${v.address}` : ""}
                </div>
                <div className="small" style={{ marginTop: "0.2rem" }}>
                  {v.seat_classes.map((c) => <span key={c} style={{ marginRight: "0.8rem" }}><i className="class-dot" style={{ background: v.class_colors?.[c] ?? "#3f7a5c" }} />{CLASS_LABEL(c)}</span>)}
                </div>
              </div>
              <Link className="btn secondary sm" href={`/admin/cms/venues/${v.id}`}><Icon name="edit" size={14} /> Edit denah</Link>
              {v.show_count === 0 && (
                <button type="button" className="ghost sm" aria-label={`Hapus gedung ${v.name}`} onClick={async () => {
                  if (!window.confirm(`Hapus gedung "${v.name}" beserta denahnya?`)) return;
                  try { await api(`/api/admin/venues/${v.id}`, { method: "DELETE", admin: true }); load(); say(true, "Gedung dihapus."); }
                  catch (err) { say(false, (err as Error).message); }
                }}><Icon name="trash" size={14} /></button>
              )}
            </div>
          ))}
        </section>
      </div>
    </>
  );
}

function SiteForm({ site, onSave }: { site: SiteContent; onSave: (p: Record<string, unknown>, text?: string) => void }) {
  const [tagline, setTagline] = useState(site.theater_tagline);
  const [prices, setPrices] = useState<Record<string, string>>(() =>
    Object.fromEntries(site.seat_classes.map((c) => [c, String(Number(site.default_seat_prices[c] ?? ""))])));

  return (
    <section className="card">
      <div className="card-title"><h3>Tampilan situs</h3><span className="spacer" /><Link href="/" target="_blank" className="btn ghost sm"><Icon name="external" size={14} /> Lihat beranda</Link></div>

      <h4 style={{ margin: "0 0 0.5rem" }}>Gambar latar beranda</h4>
      <p className="muted small" style={{ marginTop: 0 }}>Foto besar di bagian atas beranda, di belakang judul. Tanpa foto, beranda memakai motif tirai hijau. Pilih foto mendatar (landscape).</p>
      <ImagePicker shape="wide" value={site.hero_image_url} hint="Disarankan minimal 1600 px lebar."
        onChange={(url) => onSave({ hero_image_url: url }, url ? "Gambar beranda diganti." : "Gambar beranda dihapus.")} />

      <hr className="divider" />
      <h4 style={{ margin: "0 0 0.5rem" }}>Logo</h4>
      <ImagePicker shape="logo" value={site.theater_logo_url} hint="PNG transparan paling bagus. Hapus = kembali ke pengaturan bawaan."
        onChange={(url) => onSave({ theater_logo_url: url }, url ? "Logo diganti." : "Logo dikembalikan ke bawaan.")} />
      <form className="row" style={{ alignItems: "flex-end" }} onSubmit={(e) => { e.preventDefault(); onSave({ theater_tagline: tagline }); }}>
        <label style={{ flex: "1 1 280px", marginBottom: 0 }}>Tagline
          <input maxLength={200} value={tagline} onChange={(e) => setTagline(e.target.value)} />
        </label>
        <button type="submit" className="secondary">Simpan tagline</button>
      </form>

      <hr className="divider" />
      <h4 style={{ margin: "0 0 0.5rem" }}>Harga bawaan untuk jadwal baru</h4>
      <p className="muted small" style={{ marginTop: 0 }}>Dipakai saat membuat jadwal baru. Harga jadwal yang sudah ada diubah di halaman produksinya.</p>
      <form onSubmit={(e) => {
        e.preventDefault();
        onSave({ default_seat_prices: Object.fromEntries(Object.entries(prices).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])) }, "Harga bawaan disimpan.");
      }}>
        <div className="price-grid">
          {site.seat_classes.map((c) => (
            <label key={c}>{CLASS_LABEL(c)} (Rp)
              <input type="number" min={1} step={1} inputMode="numeric" required value={prices[c] ?? ""} onChange={(e) => setPrices({ ...prices, [c]: e.target.value })} />
            </label>
          ))}
        </div>
        <div className="form-actions"><button type="submit" className="secondary">Simpan harga bawaan</button></div>
      </form>
    </section>
  );
}
