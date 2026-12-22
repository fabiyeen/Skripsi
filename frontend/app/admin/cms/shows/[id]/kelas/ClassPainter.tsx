"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import AdminNav from "@/components/AdminNav";
import Icon from "@/components/Icon";
import { MapDecor, SeatShape, viewBoxOf } from "@/components/SeatCanvas";
import { api, longDate, rupiah, timeOnly, type AdminShowDetail, type Seat, type ShowDetail } from "@/lib/api";
import { className, PALETTE } from "@/lib/layout";
import { useAdmin } from "@/lib/useAdmin";

interface Data { show: AdminShowDetail; event_title: string; seats: Seat[]; layout: ShowDetail["layout"] }
interface Cls { key: string; id: string | null; name: string; color: string; price: string }

/** Admin > Konten > production > schedule > "Kelas & kursi": this show's own seat
 * classes (name, colour, price) and which seat belongs to which class. */
export default function ClassPainter({ showId }: { showId: string }) {
  const ready = useAdmin();
  const [data, setData] = useState<Data | null>(null);
  const [classes, setClasses] = useState<Cls[]>([]);
  const [assign, setAssign] = useState<Map<string, string>>(new Map());
  const [active, setActive] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const painting = useRef(false);

  const load = useCallback(() => api<Data>(`/api/admin/shows/${showId}/classes`, { admin: true }).then((d) => {
    setData(d);
    const cs = d.show.prices.map((p) => ({ key: p.id!, id: p.id, name: p.seat_class, color: p.color ?? PALETTE[0], price: String(Number(p.price)) }));
    setClasses(cs);
    setAssign(new Map());
    setActive((a) => (cs.some((c) => c.key === a) ? a : cs[0]?.key ?? ""));
  }).catch((e) => setMsg({ ok: false, text: e.message })), [showId]);
  useEffect(() => { if (ready) load(); }, [ready, load]);

  const classOf = useCallback((s: Seat) => assign.get(s.id) ?? s.class_id ?? "", [assign]);
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const s of data?.seats ?? []) m.set(classOf(s), (m.get(classOf(s)) ?? 0) + 1);
    return m;
  }, [data, classOf]);
  const dirty = assign.size > 0 || classes.length !== (data?.show.prices.length ?? 0) || classes.some((c) => {
    const p = data?.show.prices.find((x) => x.id === c.id);
    return !p || p.seat_class !== c.name || p.color !== c.color || Number(p.price) !== Number(c.price);
  });

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function paint(seatId: string | null) {
    if (!seatId || !data || !active) return;
    const s = data.seats.find((x) => x.id === seatId);
    if (!s || s.status !== "AVAILABLE" || classOf(s) === active) return;
    setAssign((m) => {
      const next = new Map(m);
      if (s.class_id === active) next.delete(s.id); else next.set(s.id, active);
      return next;
    });
  }
  const seatAt = (x: number, y: number) => (document.elementFromPoint(x, y)?.closest("[data-id]") as Element | null)?.getAttribute("data-id") ?? null;

  function addClass() {
    let i = classes.length + 1, name = `Kelas ${i}`;
    while (classes.some((c) => c.name.toLowerCase() === name.toLowerCase())) name = `Kelas ${++i}`;
    const color = PALETTE.find((p) => !classes.some((c) => c.color === p)) ?? PALETTE[i % PALETTE.length];
    const key = `new-${Date.now()}`;
    setClasses([...classes, { key, id: null, name, color, price: classes[0]?.price ?? "50000" }]);
    setActive(key);
  }

  async function save() {
    const names = classes.map((c) => c.name.trim().toLowerCase());
    if (names.some((n) => !n)) return setMsg({ ok: false, text: "Nama kelas tidak boleh kosong." });
    if (new Set(names).size !== names.length) return setMsg({ ok: false, text: "Ada dua kelas dengan nama yang sama." });
    if (classes.some((c) => !(Number(c.price) > 0))) return setMsg({ ok: false, text: "Isi harga setiap kelas (lebih dari 0)." });
    setBusy(true);
    try {
      await api(`/api/admin/shows/${showId}/classes`, {
        method: "PUT", admin: true,
        body: JSON.stringify({
          classes: classes.map((c) => ({ id: c.id, key: c.key, name: c.name.trim(), color: c.color, price: Number(c.price) })),
          assign: Object.fromEntries(assign),
        }),
      });
      await load();
      setMsg({ ok: true, text: "Kelas & harga disimpan. Berlaku untuk pembeli berikutnya." });
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } finally { setBusy(false); }
  }

  if (!ready) return null;
  if (!data) return <><AdminNav /><div className="container page">{msg ? <div className="alert error">{msg.text}</div> : <div className="skeleton" style={{ height: 400 }} />}</div></>;

  const vb = viewBoxOf(data.seats, data.layout);
  const colorOf = (key: string) => classes.find((c) => c.key === key)?.color ?? "#777";
  const taken = data.seats.filter((s) => s.status !== "AVAILABLE").length;

  return (
    <>
      <AdminNav />
      <div className="container page">
        <Link href={`/admin/cms/events/${data.show.event_id}`} className="backlink" style={{ marginTop: "1rem" }}><Icon name="back" size={15} /> {data.event_title}</Link>
        <div className="page-head" style={{ marginTop: "0.2rem" }}>
          <div>
            <div className="eyebrow">Kelas & kursi · {data.show.venue_name}</div>
            <h1>{longDate(data.show.starts_at)} · {timeOnly(data.show.starts_at)}</h1>
          </div>
        </div>
        {msg && <div className={`alert ${msg.ok ? "ok" : "error"}`} role="status">{msg.text}</div>}

        <section className="card">
          <div className="card-title"><h3>Kelas jadwal ini</h3><span className="spacer" /><span className="muted small">Hanya untuk jadwal ini. Jadwal lain tidak berubah.</span></div>
          <div className="painter-classes" role="radiogroup" aria-label="Kelas yang sedang dipakai untuk mewarnai kursi">
            {classes.map((c) => {
              const n = counts.get(c.key) ?? 0;
              return (
                <div key={c.key} className={`painter-class${active === c.key ? " on" : ""}`} onClick={() => setActive(c.key)}>
                  <input type="radio" name="active-class" checked={active === c.key} onChange={() => setActive(c.key)} aria-label={`Warnai kursi dengan ${className(c.name)}`} />
                  <input type="color" value={c.color} aria-label="Warna" onChange={(e) => setClasses(classes.map((x) => x.key === c.key ? { ...x, color: e.target.value } : x))} />
                  <input value={className(c.name)} maxLength={40} aria-label="Nama kelas"
                    onChange={(e) => setClasses(classes.map((x) => x.key === c.key ? { ...x, name: e.target.value } : x))} />
                  <label className="pc-price" style={{ margin: 0 }}>
                    <input type="number" min={1} step={1} inputMode="numeric" aria-label={`Harga ${c.name} (Rp)`} placeholder="Harga (Rp)" value={c.price}
                      onChange={(e) => setClasses(classes.map((x) => x.key === c.key ? { ...x, price: e.target.value } : x))} />
                  </label>
                  <span className="small muted" style={{ whiteSpace: "nowrap" }}>{n} kursi</span>
                  <button type="button" className="ghost sm" disabled={n > 0 || classes.length === 1} title={n > 0 ? "Pindahkan dulu kursinya ke kelas lain" : "Hapus kelas"}
                    aria-label={`Hapus kelas ${c.name}`} onClick={(e) => { e.stopPropagation(); setClasses(classes.filter((x) => x.key !== c.key)); if (active === c.key) setActive(classes[0].key); }}>
                    <Icon name="trash" size={14} />
                  </button>
                </div>
              );
            })}
          </div>
          <div className="form-actions">
            <button type="button" className="secondary sm" onClick={addClass}><Icon name="plus" size={14} /> Tambah kelas</button>
          </div>
        </section>

        <section className="card seatmap-wrap painter-map">
          <div className="card-title">
            <h3>Warnai kursi</h3><span className="spacer" />
            <span className="small muted">Pilih kelas di atas, lalu klik atau sapukan jari/mouse di atas kursi.</span>
          </div>
          {taken > 0 && <p className="tiny muted" style={{ marginTop: 0 }}>{taken} kursi yang sedang dipesan atau sudah terjual tidak bisa pindah kelas (tampil pudar).</p>}
          <div className="seatmap">
            <svg className="smap" viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`} width="100%"
              // the whole hall must fit on screen: painting uses the drag gesture, so a finger cannot scroll the map
              style={{ maxWidth: `min(${vb.w * 1.5}px, ${(72 * vb.w) / vb.h}vh)` }}
              onPointerDown={(e) => { painting.current = true; (e.currentTarget as Element).setPointerCapture(e.pointerId); paint(seatAt(e.clientX, e.clientY)); }}
              onPointerMove={(e) => { if (painting.current) paint(seatAt(e.clientX, e.clientY)); }}
              onPointerUp={() => { painting.current = false; }} onPointerCancel={() => { painting.current = false; }}>
              <MapDecor layout={data.layout} seats={data.seats} />
              {data.seats.map((s) => (
                <g key={s.id} data-id={s.id} className={`smap-seat${s.status !== "AVAILABLE" ? " dim" : ""}`} transform={`translate(${s.x} ${s.y}) rotate(${s.rotation})`}>
                  <title>{`${s.label} · ${className(classes.find((c) => c.key === classOf(s))?.name ?? "")}`}</title>
                  <SeatShape number={s.seat_number} color={colorOf(classOf(s))} />
                </g>
              ))}
            </svg>
          </div>
          <div className="legend">
            {classes.map((c) => <span key={c.key}><i className="l-class" style={{ "--c": c.color } as React.CSSProperties} />{className(c.name)} <b>{Number(c.price) > 0 ? rupiah(c.price) : "—"}</b></span>)}
          </div>
        </section>

        <div className="form-actions" style={{ position: "sticky", bottom: 0, background: "var(--ink)", padding: "0.7rem 0", zIndex: 5 }}>
          <button type="button" disabled={!dirty || busy} onClick={save}>{busy ? "Menyimpan…" : "Simpan kelas & harga"}</button>
          {dirty && <button type="button" className="ghost sm" onClick={load}>Batalkan perubahan</button>}
          <span className="muted small">Pesanan yang sudah ada tetap memakai harga lama.</span>
        </div>
      </div>
    </>
  );
}
