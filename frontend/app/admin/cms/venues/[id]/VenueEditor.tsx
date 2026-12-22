"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import Icon from "@/components/Icon";
import SeatMap from "@/components/SeatMap";
import { SeatShape } from "@/components/SeatCanvas";
import { api, type Seat } from "@/lib/api";
import {
  blockBounds, className, rowName, contentBox, duplicateLabels, generateSeats, newBlock, newId, PALETTE, rotate, rowEndLabels,
  stagePath, REAL_VENUES, TEMPLATES, type Block, type Template, type GenSeat, type LayoutDoc, type TextLabel,
} from "@/lib/layout";
import { useAdmin } from "@/lib/useAdmin";

type Sel =
  | { kind: "none" }
  | { kind: "blocks"; ids: string[] }
  | { kind: "seats"; keys: string[] }
  | { kind: "label"; id: string }
  | { kind: "stage" };

type Drag =
  | { t: "pan"; sx: number; sy: number; vx: number; vy: number }
  | { t: "blocks"; sx: number; sy: number; orig: Record<string, { x: number; y: number }>; moved: boolean }
  | { t: "seats"; sx: number; sy: number; orig: Record<string, { dx: number; dy: number }>; moved: boolean }
  | { t: "rotate"; id: string; cx: number; cy: number; a0: number; r0: number }
  | { t: "marquee"; x0: number; y0: number; x1: number; y1: number; add: boolean; base: string[] }
  | { t: "label"; id: string; sx: number; sy: number; ox: number; oy: number; moved: boolean }
  | { t: "stage"; sx: number; sy: number; ox: number; oy: number; moved: boolean };

interface VenueData { id: string; name: string; address: string | null; layout: LayoutDoc | null; locked_keys: string[]; show_count: number; order_count: number }

const clone = <T,>(v: T): T => structuredClone(v);
const snap = (v: number, step: number) => Math.round(v / step) * step;
const parseKey = (key: string) => { const i = key.indexOf(":"); return { blockId: key.slice(0, i), rc: key.slice(i + 1) }; };

/** Admin > Konten > Gedung: draw the seats of a venue. */
export default function VenueEditor({ venueId }: { venueId: string | null }) {
  const ready = useAdmin();
  const router = useRouter();
  const [doc, setDoc] = useState<LayoutDoc | null>(null);
  const [info, setInfo] = useState({ name: "", address: "" });
  const [meta, setMeta] = useState<{ locked: Set<string>; shows: number; orders: number }>({ locked: new Set(), shows: 0, orders: 0 });
  const [sel, setSel] = useState<Sel>({ kind: "none" });
  const [mode, setMode] = useState<"blok" | "kursi">("blok");
  const [view, setView] = useState({ x: -400, y: -250, k: 1 });
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [marquee, setMarquee] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  // after creating a venue the editor reloads it with ?baru=1
  const [msg, setMsg] = useState<{ ok: boolean; text: string; notes?: string[] } | null>(() =>
    venueId && typeof window !== "undefined" && new URLSearchParams(window.location.search).get("baru")
      ? { ok: true, text: "Gedung ditambahkan. Sekarang gedung ini bisa dipilih saat membuat jadwal." } : null);
  const [preview, setPreview] = useState(false);
  const [error, setError] = useState("");
  const [histLen, setHistLen] = useState({ past: 0, future: 0 });
  const hist = useRef<{ past: LayoutDoc[]; future: LayoutDoc[]; lastKey: string; lastAt: number }>({ past: [], future: [], lastKey: "", lastAt: 0 });
  const drag = useRef<Drag | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const fitted = useRef(false);

  // ---------- load ----------
  useEffect(() => {
    if (!ready || !venueId) return;
    api<VenueData>(`/api/admin/venues/${venueId}`, { admin: true }).then((v) => {
      setDoc(v.layout ?? TEMPLATES[0].make());
      setInfo({ name: v.name, address: v.address ?? "" });
      setMeta({ locked: new Set(v.locked_keys), shows: v.show_count, orders: v.order_count });
    }).catch((e) => setError(e.message));
  }, [ready, venueId]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const seats = useMemo(() => (doc ? generateSeats(doc) : []), [doc]);
  const live = useMemo(() => seats.filter((s) => !s.removed), [seats]);
  const dups = useMemo(() => duplicateLabels(seats), [seats]);
  const seatByKey = useMemo(() => new Map(seats.map((s) => [s.key, s])), [seats]);

  // ---------- history ----------
  /** Apply a change. Changes with the same mergeKey in quick succession (typing in a
   * box, dragging a slider) become one undo step. */
  const change = (fn: (d: LayoutDoc) => void, mergeKey = "") => {
    if (!doc) return;
    const h = hist.current, now = Date.now();
    if (!(mergeKey && mergeKey === h.lastKey && now - h.lastAt < 900)) {
      h.past.push(doc);
      if (h.past.length > 100) h.past.shift();
      h.future = [];
    }
    h.lastKey = mergeKey;
    h.lastAt = now;
    const next = clone(doc);
    fn(next);
    setDoc(next);
    setDirty(true);
    setHistLen({ past: h.past.length, future: h.future.length });
  };
  /** Live update while dragging; the undo step was pushed when the drag started. */
  const liveChange = useCallback((fn: (d: LayoutDoc) => void) => {
    setDoc((cur) => { if (!cur) return cur; const next = clone(cur); fn(next); return next; });
  }, []);
  const pushHistory = useCallback(() => {
    if (!doc) return;
    hist.current.past.push(doc);
    hist.current.future = [];
    hist.current.lastKey = "";
    setDirty(true);
    setHistLen({ past: hist.current.past.length, future: 0 });
  }, [doc]);
  const undo = useCallback(() => {
    const h = hist.current;
    const prev = h.past.pop();
    if (!prev || !doc) return;
    h.future.push(doc);
    h.lastKey = "";
    setDoc(prev);
    setDirty(true);
    setHistLen({ past: h.past.length, future: h.future.length });
  }, [doc]);
  const redo = useCallback(() => {
    const h = hist.current;
    const next = h.future.pop();
    if (!next || !doc) return;
    h.past.push(doc);
    h.lastKey = "";
    setDoc(next);
    setDirty(true);
    setHistLen({ past: h.past.length, future: h.future.length });
  }, [doc]);

  // ---------- view ----------
  const hasDoc = doc !== null;
  useLayoutEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    setSize({ w: el.clientWidth, h: el.clientHeight });
    ro.observe(el);
    return () => ro.disconnect();
  }, [hasDoc]);

  const fit = useCallback(() => {
    if (!doc) return;
    const b = contentBox(live, doc.stage, doc.labels);
    const k = Math.min(2, Math.max(0.15, Math.min(size.w / (b.w + 80), size.h / (b.h + 80))));
    setView({ k, x: b.x + b.w / 2 - size.w / 2 / k, y: b.y + b.h / 2 - size.h / 2 / k });
  }, [doc, live, size]);
  useEffect(() => {
    if (doc && !fitted.current && size.w > 0) { fitted.current = true; fit(); }
  }, [doc, size, fit]);

  const toWorld = (clientX: number, clientY: number) => {
    const r = svgRef.current!.getBoundingClientRect();
    return { x: view.x + (clientX - r.left) / view.k, y: view.y + (clientY - r.top) / view.k };
  };
  const zoomAt = (factor: number, cx?: number, cy?: number) => {
    setView((v) => {
      const k = Math.min(4, Math.max(0.1, v.k * factor));
      const px = cx ?? size.w / 2, py = cy ?? size.h / 2;
      const wx = v.x + px / v.k, wy = v.y + py / v.k;
      return { k, x: wx - px / k, y: wy - py / k };
    });
  };
  // wheel zoom (needs a non-passive listener to stop the page from scrolling)
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  });

  // ---------- selection helpers ----------
  const selBlocks = sel.kind === "blocks" ? doc?.blocks.filter((b) => sel.ids.includes(b.id)) ?? [] : [];
  const selSeats = sel.kind === "seats" ? sel.keys.map((k) => seatByKey.get(k)).filter(Boolean) as GenSeat[] : [];
  const say = (ok: boolean, text: string, notes?: string[]) => setMsg({ ok, text, notes });

  function removeSeats(keys: string[], removed: boolean) {
    const blocked = removed ? keys.filter((k) => meta.locked.has(k)) : [];
    const ok = keys.filter((k) => !blocked.includes(k));
    if (blocked.length) say(false, `${blocked.length} kursi sudah ada di pesanan, jadi tidak dihapus (boleh digeser).`);
    if (!ok.length) return;
    change((d) => {
      for (const key of ok) {
        const { blockId, rc } = parseKey(key);
        const b = d.blocks.find((x) => x.id === blockId);
        if (!b) continue;
        const o = { ...(b.overrides[rc] ?? {}) };
        if (removed) o.removed = true; else delete o.removed;
        b.overrides[rc] = o;
      }
    });
  }

  function deleteBlocks(ids: string[]) {
    const lockedIn = seats.filter((s) => ids.includes(s.blockId) && meta.locked.has(s.key));
    if (lockedIn.length) {
      say(false, `Blok ini punya ${lockedIn.length} kursi yang sudah ada di pesanan, jadi tidak bisa dihapus. Hapus kursi lain satu per satu, atau geser bloknya.`);
      return;
    }
    change((d) => { d.blocks = d.blocks.filter((b) => !ids.includes(b.id)); });
    setSel({ kind: "none" });
  }

  function duplicateBlocks(ids: string[]) {
    const copies: string[] = [];
    change((d) => {
      for (const id of ids) {
        const b = d.blocks.find((x) => x.id === id);
        if (!b) continue;
        const c = { ...clone(b), id: newId(), x: b.x + 40, y: b.y + 40 };
        // a copy needs other seat labels: continue the row letters after the original
        c.rowLabels = null;
        c.rowStart = nextRowStart(d.blocks);
        copies.push(c.id);
        d.blocks.push(c);
      }
    });
    setSel({ kind: "blocks", ids: copies });
  }

  function addBlock(curved: boolean) {
    if (!doc) return;
    const b = contentBox(live, null);
    const y = live.length ? b.y + b.h + 60 : 0;
    const blk = newBlock({
      rows: 4, seatsPerRow: curved ? 14 : 10, curve: curved ? 50 : 0, y,
      rowStart: nextRowStart(doc.blocks), seatClass: doc.classes[0]?.name ?? "Reguler",
    });
    change((d) => { d.blocks.push(blk); });
    setSel({ kind: "blocks", ids: [blk.id] });
    setMode("blok");
  }

  function addLabel() {
    // under the seats, so it doesn't land on top of them; drag it where it belongs
    const b = contentBox(live, null);
    const c = live.length ? { x: b.x + b.w / 2, y: b.y + b.h + 30 } : { x: view.x + size.w / 2 / view.k, y: view.y + size.h / 2 / view.k };
    const l: TextLabel = { id: newId("t"), x: Math.round(c.x), y: Math.round(c.y), text: "PINTU MASUK", size: 13 };
    change((d) => { d.labels.push(l); });
    setSel({ kind: "label", id: l.id });
  }

  // ---------- keyboard ----------
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select")) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
      if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); return; }
      if (mod && e.key.toLowerCase() === "d" && sel.kind === "blocks") { e.preventDefault(); duplicateBlocks(sel.ids); return; }
      if (e.key === "Escape") { setSel({ kind: "none" }); return; }
      if (e.key === "Delete" || e.key === "Backspace") {
        if (sel.kind === "seats") { e.preventDefault(); removeSeats(sel.keys, true); }
        else if (sel.kind === "blocks") { e.preventDefault(); deleteBlocks(sel.ids); }
        else if (sel.kind === "label") { e.preventDefault(); change((d) => { d.labels = d.labels.filter((l) => l.id !== sel.id); }); setSel({ kind: "none" }); }
        return;
      }
      const arrows: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
      const a = arrows[e.key];
      if (a) {
        e.preventDefault();
        const step = e.shiftKey ? 10 : 1;
        const [dx, dy] = [a[0] * step, a[1] * step];
        if (sel.kind === "blocks") change((d) => { for (const b of d.blocks) if (sel.ids.includes(b.id)) { b.x += dx; b.y += dy; } }, "nudge");
        if (sel.kind === "seats") change((d) => moveSeats(d, sel.keys, dx, dy), "nudge");
        if (sel.kind === "label") change((d) => { const l = d.labels.find((x) => x.id === sel.id); if (l) { l.x += dx; l.y += dy; } }, "nudge");
        if (sel.kind === "stage") change((d) => { if (d.stage) { d.stage.x += dx; d.stage.y += dy; } }, "nudge");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // ---------- pointer ----------
  function onPointerDown(e: React.PointerEvent<SVGSVGElement>) {
    if (!doc || e.button === 2) return;
    const el = (e.target as Element).closest("[data-kind]");
    const kind = el?.getAttribute("data-kind");
    const id = el?.getAttribute("data-id") ?? "";
    const p = toWorld(e.clientX, e.clientY);
    svgRef.current!.setPointerCapture(e.pointerId);
    const panKey = e.button === 1 || e.altKey;

    if (panKey || (!kind && mode === "blok")) {
      if (!panKey) setSel({ kind: "none" });
      drag.current = { t: "pan", sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y };
      return;
    }
    if (!kind && mode === "kursi") {
      const base = e.shiftKey && sel.kind === "seats" ? sel.keys : [];
      drag.current = { t: "marquee", x0: p.x, y0: p.y, x1: p.x, y1: p.y, add: e.shiftKey, base };
      setMarquee({ x0: p.x, y0: p.y, x1: p.x, y1: p.y });
      return;
    }
    if (kind === "rotate") {
      const b = doc.blocks.find((x) => x.id === id)!;
      const bb = blockBounds(b);
      const [cx, cy] = rotate(bb.x + bb.w / 2, bb.y + bb.h / 2, b.rotation);
      const c = { x: b.x + cx, y: b.y + cy };
      pushHistory();
      drag.current = { t: "rotate", id, cx: c.x, cy: c.y, a0: Math.atan2(p.y - c.y, p.x - c.x), r0: b.rotation };
      return;
    }
    if (kind === "stage") {
      setSel({ kind: "stage" });
      drag.current = { t: "stage", sx: p.x, sy: p.y, ox: doc.stage!.x, oy: doc.stage!.y, moved: false };
      return;
    }
    if (kind === "label") {
      const l = doc.labels.find((x) => x.id === id)!;
      setSel({ kind: "label", id });
      drag.current = { t: "label", id, sx: p.x, sy: p.y, ox: l.x, oy: l.y, moved: false };
      return;
    }
    if (kind === "seat" && mode === "kursi") {
      let keys = sel.kind === "seats" ? sel.keys : [];
      if (e.shiftKey || e.ctrlKey || e.metaKey) keys = keys.includes(id) ? keys.filter((k) => k !== id) : [...keys, id];
      else if (!keys.includes(id)) keys = [id];
      setSel({ kind: "seats", keys });
      const orig: Record<string, { dx: number; dy: number }> = {};
      for (const k of keys) {
        const { blockId, rc } = parseKey(k);
        const o = doc.blocks.find((b) => b.id === blockId)?.overrides[rc];
        orig[k] = { dx: o?.dx ?? 0, dy: o?.dy ?? 0 };
      }
      drag.current = { t: "seats", sx: p.x, sy: p.y, orig, moved: false };
      return;
    }
    // a seat or the block frame in "Blok" mode: select and move the block
    const blockId = kind === "seat" ? parseKey(id).blockId : id;
    let ids = sel.kind === "blocks" ? sel.ids : [];
    if (e.shiftKey) ids = ids.includes(blockId) ? ids.filter((x) => x !== blockId) : [...ids, blockId];
    else if (!ids.includes(blockId)) ids = [blockId];
    setSel({ kind: "blocks", ids });
    const orig: Record<string, { x: number; y: number }> = {};
    for (const b of doc.blocks) if (ids.includes(b.id)) orig[b.id] = { x: b.x, y: b.y };
    drag.current = { t: "blocks", sx: p.x, sy: p.y, orig, moved: false };
  }

  function onPointerMove(e: React.PointerEvent<SVGSVGElement>) {
    const d = drag.current;
    if (!d) return;
    if (d.t === "pan") {
      setView((v) => ({ ...v, x: d.vx - (e.clientX - d.sx) / v.k, y: d.vy - (e.clientY - d.sy) / v.k }));
      return;
    }
    const p = toWorld(e.clientX, e.clientY);
    const fine = e.altKey;
    if (d.t === "marquee") {
      d.x1 = p.x; d.y1 = p.y;
      setMarquee({ x0: d.x0, y0: d.y0, x1: p.x, y1: p.y });
      return;
    }
    if (d.t === "blocks" || d.t === "seats") {
      let dx = p.x - d.sx, dy = p.y - d.sy;
      if (!d.moved && Math.hypot(dx, dy) * view.k < 3) return;
      if (!d.moved) { pushHistory(); d.moved = true; }
      if (!fine) { dx = snap(dx, d.t === "blocks" ? 4 : 2); dy = snap(dy, d.t === "blocks" ? 4 : 2); }
      if (d.t === "blocks") liveChange((doc) => { for (const b of doc.blocks) if (d.orig[b.id]) { b.x = d.orig[b.id].x + dx; b.y = d.orig[b.id].y + dy; } });
      else liveChange((doc) => {
        for (const [k, o] of Object.entries(d.orig)) {
          const { blockId, rc } = parseKey(k);
          const b = doc.blocks.find((x) => x.id === blockId);
          if (b) b.overrides[rc] = { ...(b.overrides[rc] ?? {}), dx: o.dx + dx, dy: o.dy + dy };
        }
      });
      return;
    }
    if (d.t === "rotate") {
      const a = Math.atan2(p.y - d.cy, p.x - d.cx);
      let r = d.r0 + ((a - d.a0) * 180) / Math.PI;
      r = ((r + 540) % 360) - 180;
      r = e.shiftKey ? snap(r, 15) : Math.round(r);
      liveChange((doc) => {
        const b = doc.blocks.find((x) => x.id === d.id);
        if (!b) return;
        // rotate around the block centre, not around its anchor
        const bb = blockBounds(b);
        const [c0x, c0y] = rotate(bb.x + bb.w / 2, bb.y + bb.h / 2, b.rotation);
        const [c1x, c1y] = rotate(bb.x + bb.w / 2, bb.y + bb.h / 2, r);
        b.x += c0x - c1x; b.y += c0y - c1y; b.rotation = r;
      });
      return;
    }
    if (d.t === "label" || d.t === "stage") {
      // a click that only selects must not count as a change (undo step, "belum disimpan")
      if (!d.moved && Math.hypot(p.x - d.sx, p.y - d.sy) * view.k < 3) return;
      if (!d.moved) { pushHistory(); d.moved = true; }
      const nx = fine ? d.ox + p.x - d.sx : snap(d.ox + p.x - d.sx, 2), ny = fine ? d.oy + p.y - d.sy : snap(d.oy + p.y - d.sy, 2);
      liveChange((doc) => {
        if (d.t === "stage" && doc.stage) { doc.stage.x = nx; doc.stage.y = ny; }
        if (d.t === "label") { const l = doc.labels.find((x) => x.id === d.id); if (l) { l.x = nx; l.y = ny; } }
      });
    }
  }

  function onPointerUp() {
    const d = drag.current;
    drag.current = null;
    if (d?.t === "marquee") {
      const x0 = Math.min(d.x0, d.x1), x1 = Math.max(d.x0, d.x1), y0 = Math.min(d.y0, d.y1), y1 = Math.max(d.y0, d.y1);
      const inside = seats.filter((s) => s.x >= x0 && s.x <= x1 && s.y >= y0 && s.y <= y1).map((s) => s.key);
      const keys = [...new Set([...d.base, ...inside])];
      setSel(keys.length ? { kind: "seats", keys } : { kind: "none" });
      setMarquee(null);
    }
  }

  // ---------- save ----------
  async function save() {
    if (!doc) return;
    if (!info.name.trim()) { say(false, "Isi nama gedung dulu."); return; }
    if (live.length === 0) { say(false, "Denah belum punya kursi."); return; }
    if (dups.size) { say(false, "Ada nomor kursi yang sama (ditandai merah). Ubah huruf baris atau nomor awal salah satu blok."); return; }
    setBusy(true);
    // the backend trims class names on seats, so trim them in the drawing too: otherwise
    // "VIP " loses its colour and default price
    const saved = clone(doc);
    for (const c of saved.classes) c.name = c.name.trim();
    for (const b of saved.blocks) { b.seatClass = b.seatClass.trim(); for (const o of Object.values(b.overrides)) if (o.cls) o.cls = o.cls.trim(); }
    const body = {
      name: info.name.trim(), address: info.address.trim() || null, layout: saved,
      seats: live.map((s) => ({ key: s.key, section: s.section.trim(), row_label: s.row_label, seat_number: s.seat_number,
        seat_class: s.seat_class, x: s.x, y: s.y, rotation: s.rotation })),
    };
    try {
      if (venueId) {
        const r = await api<{ notes: string[] }>(`/api/admin/venues/${venueId}/layout`, { method: "PUT", admin: true, body: JSON.stringify(body) });
        setDirty(false);
        say(true, `Denah disimpan: ${live.length} kursi.`, r.notes);
      } else {
        const r = await api<{ id: string }>("/api/admin/venues/layout", { method: "POST", admin: true, body: JSON.stringify(body) });
        setDirty(false);
        setMsg({ ok: true, text: "Gedung ditambahkan. Sekarang gedung ini bisa dipilih saat membuat jadwal." });
        router.replace(`/admin/cms/venues/${r.id}?baru=1`);
      }
    } catch (e) { say(false, (e as Error).message); } finally { setBusy(false); }
  }

  if (!ready) return null;
  if (error) return <div className="container page"><div className="alert error">{error}</div></div>;
  if (!venueId && !doc) return <TemplatePicker onPick={(t) => {
    setDoc(t.make());
    setDirty(true);
    if (t.venueName) setInfo((i) => ({ ...i, name: i.name || t.venueName! }));
    if (t.real) setMsg({ ok: true, text: `Denah ${t.name} ini perkiraan dari denah publik. Cek jumlah dan nomor kursi dengan pihak gedung, lalu sesuaikan di sini sebelum dijual.` });
  }} />;
  if (!doc) return <div className="container page"><div className="skeleton" style={{ height: 400 }} /></div>;

  const vb = `${view.x} ${view.y} ${(size.w || 1) / view.k} ${(size.h || 1) / view.k}`;
  const showNumbers = view.k >= 0.55;
  const colorOf = (n: string) => doc.classes.find((c) => c.name === n)?.color ?? "#777";
  const counts = new Map<string, number>();
  for (const s of live) counts.set(s.seat_class, (counts.get(s.seat_class) ?? 0) + 1);

  return (
    <div className="ved">
      {/* ---------- top bar ---------- */}
      <header className="ved-top">
        <Link href="/admin/cms" className="btn ghost sm" onClick={(e) => { if (dirty && !window.confirm("Perubahan denah belum disimpan. Tinggalkan halaman?")) e.preventDefault(); }}>
          <Icon name="back" size={15} /> Konten
        </Link>
        <input className="ved-name" aria-label="Nama gedung" placeholder="Nama gedung" maxLength={120} value={info.name}
          onChange={(e) => { setInfo({ ...info, name: e.target.value }); setDirty(true); }} />
        <span className="ved-count"><b>{live.length}</b> kursi</span>
        <span className="spacer" />
        <button type="button" className="secondary sm" onClick={() => setPreview(true)}><Icon name="eye" size={14} /> Pratinjau pembeli</button>
        <button type="button" className="sm" disabled={busy || (!dirty && !!venueId)} onClick={save}>{busy ? "Menyimpan…" : venueId ? "Simpan denah" : "Simpan gedung"}</button>
      </header>
      {msg && (
        <div className={`alert ${msg.ok ? "ok" : "error"} ved-alert`} role="status">
          {msg.text}
          {msg.notes?.map((n) => <div key={n} className="small">{n}</div>)}
          <button type="button" className="ghost sm" aria-label="Tutup" onClick={() => setMsg(null)}><Icon name="x" size={14} /></button>
        </div>
      )}
      {meta.orders > 0 && (
        <div className="notice ved-alert"><Icon name="lock" size={15} />
          <span>Gedung ini sudah punya {meta.orders} pesanan. Kursi bergembok sudah ada di pesanan: boleh digeser, tapi tidak bisa dihapus atau diganti nomornya.</span>
        </div>
      )}

      <div className="ved-body">
        {/* ---------- canvas ---------- */}
        <div className="ved-canvas-wrap">
          <div className="ved-tools" role="toolbar" aria-label="Alat denah">
            <div className="seg" role="group" aria-label="Mode">
              <button type="button" className={mode === "blok" ? "on" : ""} onClick={() => { setMode("blok"); if (sel.kind === "seats") setSel({ kind: "none" }); }} title="Pilih dan geser blok baris">
                <Icon name="move" size={14} /> Blok</button>
              <button type="button" className={mode === "kursi" ? "on" : ""} onClick={() => { setMode("kursi"); if (sel.kind === "blocks") setSel({ kind: "none" }); }} title="Pilih kursi satu per satu (tarik kotak untuk banyak kursi)">
                <Icon name="pointer" size={14} /> Kursi</button>
            </div>
            <button type="button" className="secondary sm" onClick={() => addBlock(false)}><Icon name="plus" size={14} /> Blok lurus</button>
            <button type="button" className="secondary sm" onClick={() => addBlock(true)}><Icon name="plus" size={14} /> Blok lengkung</button>
            <button type="button" className="secondary sm" onClick={addLabel}><Icon name="text" size={14} /> Teks</button>
            {!doc.stage && <button type="button" className="secondary sm" onClick={() => change((d) => { d.stage = { x: 0, y: -110, w: 380, h: 46, label: "PANGGUNG", shape: "arc" }; })}>+ Panggung</button>}
            <span className="spacer" />
            <button type="button" className="ghost sm" onClick={undo} disabled={!histLen.past} title="Batalkan (Ctrl+Z)" aria-label="Batalkan"><Icon name="undo" size={15} /></button>
            <button type="button" className="ghost sm" onClick={redo} disabled={!histLen.future} title="Ulangi (Ctrl+Y)" aria-label="Ulangi"><Icon name="redo" size={15} /></button>
            <button type="button" className="ghost sm" onClick={() => zoomAt(1 / 1.25)} aria-label="Perkecil"><Icon name="minus" size={15} /></button>
            <span className="tiny muted" style={{ minWidth: 38, textAlign: "center" }}>{Math.round(view.k * 100)}%</span>
            <button type="button" className="ghost sm" onClick={() => zoomAt(1.25)} aria-label="Perbesar"><Icon name="plus" size={15} /></button>
            <button type="button" className="ghost sm" onClick={fit} title="Pas di layar" aria-label="Pas di layar"><Icon name="fit" size={15} /></button>
          </div>
          <div ref={boxRef} className={`ved-canvas mode-${mode}`}>
            <svg ref={svgRef} viewBox={vb} width={size.w || 1} height={size.h || 1}
              onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}
              onContextMenu={(e) => e.preventDefault()}>
              <defs>
                <pattern id="ved-grid" width="40" height="40" patternUnits="userSpaceOnUse">
                  <path d="M40 0H0V40" fill="none" stroke="rgba(201,162,74,0.07)" strokeWidth={1 / view.k} />
                </pattern>
              </defs>
              <rect x={view.x} y={view.y} width={size.w / view.k} height={size.h / view.k} fill="url(#ved-grid)" />

              {doc.stage && (
                <g data-kind="stage" className={`smap-stage ved-stage${sel.kind === "stage" ? " on" : ""}`}>
                  <path d={stagePath(doc.stage)} />
                  <text x={doc.stage.x} y={doc.stage.y + 4} textAnchor="middle">{doc.stage.label}</text>
                </g>
              )}
              {doc.labels.map((l) => (
                <text key={l.id} data-kind="label" data-id={l.id} className={`smap-text ved-label${sel.kind === "label" && sel.id === l.id ? " on" : ""}`}
                  x={l.x} y={l.y} fontSize={l.size ?? 13} textAnchor="middle" dominantBaseline="middle"
                  transform={l.rotation ? `rotate(${l.rotation} ${l.x} ${l.y})` : undefined}>{l.text}</text>
              ))}

              {/* block frames (drag area) */}
              {doc.blocks.map((b) => {
                const bb = blockBounds(b);
                const on = sel.kind === "blocks" && sel.ids.includes(b.id);
                return (
                  <g key={b.id} transform={`translate(${b.x} ${b.y}) rotate(${b.rotation})`}>
                    <rect data-kind="block" data-id={b.id} className={`ved-frame${on ? " on" : ""}`} x={bb.x} y={bb.y} width={bb.w} height={bb.h} rx={10} />
                    {on && sel.kind === "blocks" && sel.ids.length === 1 && (
                      <g>
                        <line x1={bb.x + bb.w / 2} y1={bb.y} x2={bb.x + bb.w / 2} y2={bb.y - 28 / view.k} className="ved-handle-line" />
                        <circle data-kind="rotate" data-id={b.id} className="ved-handle" cx={bb.x + bb.w / 2} cy={bb.y - 28 / view.k} r={8 / view.k}>
                          <title>Tarik untuk memutar (Shift = per 15°)</title>
                        </circle>
                      </g>
                    )}
                  </g>
                );
              })}

              {/* row names */}
              <g aria-hidden="true">{rowEndLabels(live).map((r) => <text key={r.key} className="smap-row" x={r.x} y={r.y} textAnchor="middle" dominantBaseline="central">{r.text}</text>)}</g>

              {/* seats */}
              {seats.map((s) => {
                const on = sel.kind === "seats" && sel.keys.includes(s.key);
                const cls = ["smap-seat", "ved-seat", s.removed ? "removed" : "", on ? "sel" : "", dups.has(s.key) ? "dup" : "", meta.locked.has(s.key) ? "locked" : ""].join(" ");
                if (s.removed && mode !== "kursi" && !on) return null;
                return (
                  <g key={s.key} data-kind="seat" data-id={s.key} className={cls} transform={`translate(${s.x} ${s.y}) rotate(${s.rotation})`}>
                    <SeatShape number={showNumbers && !s.removed ? s.seat_number : undefined} color={colorOf(s.seat_class)} />
                    {meta.locked.has(s.key) && <circle className="ved-lock" cx={10} cy={-9} r={3.2} />}
                  </g>
                );
              })}

              {marquee && (
                <rect className="ved-marquee" x={Math.min(marquee.x0, marquee.x1)} y={Math.min(marquee.y0, marquee.y1)}
                  width={Math.abs(marquee.x1 - marquee.x0)} height={Math.abs(marquee.y1 - marquee.y0)} />
              )}
            </svg>
            <div className="ved-hint tiny">
              {mode === "blok"
                ? "Klik blok untuk memilih, tarik untuk menggeser, putar dengan bulatan di atasnya. Tarik area kosong untuk menggeser layar, gulir untuk zoom."
                : "Klik kursi (Shift = tambah), atau tarik kotak untuk memilih banyak. Tarik kursi untuk menggeser. Delete = hapus. Alt + tarik = geser layar."}
            </div>
          </div>
        </div>

        {/* ---------- side panel ---------- */}
        <aside className="ved-panel">
          {sel.kind === "blocks" && selBlocks.length === 1 && (
            <BlockPanel key={selBlocks[0].id} b={selBlocks[0]} doc={doc} change={change} seats={seats}
              onDuplicate={() => duplicateBlocks([selBlocks[0].id])} onDelete={() => deleteBlocks([selBlocks[0].id])} />
          )}
          {sel.kind === "blocks" && selBlocks.length > 1 && (
            <section>
              <h4>{selBlocks.length} blok dipilih</h4>
              <div className="form-actions">
                <button type="button" className="secondary sm" onClick={() => duplicateBlocks(sel.ids)}><Icon name="copy" size={14} /> Gandakan</button>
                <button type="button" className="danger sm" onClick={() => deleteBlocks(sel.ids)}><Icon name="trash" size={14} /> Hapus</button>
              </div>
            </section>
          )}
          {sel.kind === "seats" && (
            <SeatsPanel seats={selSeats} doc={doc} locked={meta.locked}
              onClass={(cls) => change((d) => { for (const s of selSeats) { const b = d.blocks.find((x) => x.id === s.blockId)!; const rc = `${s.r}:${s.c}`; const o = { ...(b.overrides[rc] ?? {}) }; if (cls === b.seatClass) delete o.cls; else o.cls = cls; b.overrides[rc] = o; } })}
              onRemove={(rm) => removeSeats(sel.keys, rm)}
              onResetPos={() => change((d) => { for (const s of selSeats) { const b = d.blocks.find((x) => x.id === s.blockId)!; const rc = `${s.r}:${s.c}`; const o = { ...(b.overrides[rc] ?? {}) }; delete o.dx; delete o.dy; b.overrides[rc] = o; } })}
              onClear={() => setSel({ kind: "none" })} />
          )}
          {sel.kind === "label" && (() => {
            const l = doc.labels.find((x) => x.id === sel.id);
            if (!l) return null;
            const set = (patch: Partial<TextLabel>, k: string) => change((d) => { Object.assign(d.labels.find((x) => x.id === l.id)!, patch); }, k);
            return (
              <section>
                <h4>Teks</h4>
                <label>Tulisan<input maxLength={40} value={l.text} onChange={(e) => set({ text: e.target.value }, "lt")} /></label>
                <div className="ved-2">
                  <label>Ukuran<input type="number" min={8} max={60} value={l.size ?? 13} onChange={(e) => set({ size: Number(e.target.value) || 13 }, "ls")} /></label>
                  <label>Sudut (°)<input type="number" min={-180} max={180} value={l.rotation ?? 0} onChange={(e) => set({ rotation: Number(e.target.value) || 0 }, "lr")} /></label>
                </div>
                <button type="button" className="danger sm" onClick={() => { change((d) => { d.labels = d.labels.filter((x) => x.id !== l.id); }); setSel({ kind: "none" }); }}><Icon name="trash" size={14} /> Hapus teks</button>
              </section>
            );
          })()}
          {sel.kind === "stage" && doc.stage && (
            <section>
              <h4>Panggung</h4>
              <label>Tulisan<input maxLength={30} value={doc.stage.label} onChange={(e) => change((d) => { d.stage!.label = e.target.value; }, "sl")} /></label>
              <div className="ved-2">
                <label>Lebar<input type="number" min={60} max={3000} value={doc.stage.w} onChange={(e) => change((d) => { d.stage!.w = Number(e.target.value) || 60; }, "sw")} /></label>
                <label>Tinggi<input type="number" min={20} max={1000} value={doc.stage.h} onChange={(e) => change((d) => { d.stage!.h = Number(e.target.value) || 20; }, "sh")} /></label>
              </div>
              <label>Bentuk
                <select value={doc.stage.shape ?? "arc"} onChange={(e) => change((d) => { d.stage!.shape = e.target.value as "arc" | "rect"; })}>
                  <option value="arc">Melengkung ke penonton</option>
                  <option value="rect">Kotak</option>
                </select>
              </label>
              <button type="button" className="danger sm" onClick={() => { change((d) => { d.stage = null; }); setSel({ kind: "none" }); }}><Icon name="trash" size={14} /> Hapus panggung</button>
            </section>
          )}
          {sel.kind === "none" && (
            <>
              <section>
                <h4>Gedung</h4>
                <label>Alamat<input maxLength={500} value={info.address} placeholder="mis. Jl. Gunung Sahari No. 1" onChange={(e) => { setInfo({ ...info, address: e.target.value }); setDirty(true); }} /></label>
                {meta.shows > 0 && <p className="tiny muted">Dipakai {meta.shows} jadwal. Kursi baru otomatis ikut dijual di jadwal itu.</p>}
              </section>
              <ClassesPanel doc={doc} counts={counts} change={change} />
              <section className="ved-help">
                <h4>Cara pakai</h4>
                <ol className="small muted">
                  <li>Tambah <b>blok</b> (lurus atau lengkung), lalu atur jumlah baris, kursi, lengkung dan sudutnya di panel ini.</li>
                  <li>Geser blok ke tempatnya. Putar dengan bulatan emas di atas blok.</li>
                  <li>Mode <b>Kursi</b>: pilih kursi untuk dihapus (tangga, tiang), digeser, atau diberi kelas lain.</li>
                  <li>Cek <b>Pratinjau pembeli</b>, lalu <b>Simpan</b>.</li>
                </ol>
              </section>
            </>
          )}
        </aside>
      </div>

      {preview && (
        <div className="modal-back" role="dialog" aria-modal="true" aria-label="Pratinjau denah pembeli" onClick={() => setPreview(false)}>
          <div className="modal card seatmap-wrap" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 980, width: "100%" }}>
            <div className="card-title"><h3>Pratinjau: denah yang dilihat pembeli</h3><span className="spacer" /><button type="button" className="ghost sm" onClick={() => setPreview(false)}><Icon name="x" size={15} /> Tutup</button></div>
            <SeatMap preview layout={doc} seats={live.map((s): Seat => ({
              id: s.key, label: `${s.section.trim()} ${s.row_label}${s.seat_number}`.trim(), section: s.section, row_label: s.row_label, seat_number: s.seat_number,
              seat_class: s.seat_class, price: "0", status: "AVAILABLE", x: s.x, y: s.y, rotation: s.rotation, class_id: null, class_color: colorOf(s.seat_class),
            }))} />
          </div>
        </div>
      )}
    </div>
  );
}

function moveSeats(d: LayoutDoc, keys: string[], dx: number, dy: number) {
  for (const k of keys) {
    const { blockId, rc } = parseKey(k);
    const b = d.blocks.find((x) => x.id === blockId);
    if (!b) continue;
    const o = { ...(b.overrides[rc] ?? {}) };
    o.dx = (o.dx ?? 0) + dx; o.dy = (o.dy ?? 0) + dy;
    b.overrides[rc] = o;
  }
}

/** Row letter after the last one used by any block, so a new block gets new labels. */
function nextRowStart(blocks: Block[]): string {
  let max = 0;
  for (const b of blocks) for (let r = 0; r < b.rows; r++) {
    const s = (b.rowLabels?.[r] || "").trim() || "";
    const label = s || rowName(b.rowStart, r);
    if (/^[A-Z]+$/.test(label)) { let n = 0; for (const ch of label) n = n * 26 + ch.charCodeAt(0) - 64; max = Math.max(max, n); }
  }
  let n = max + 1, out = "";
  while (n > 0) { const m = (n - 1) % 26; out = String.fromCharCode(65 + m) + out; n = Math.floor((n - 1) / 26); }
  return out || "A";
}

// ---------------------------------------------------------------- panels

type Change = (fn: (d: LayoutDoc) => void, mergeKey?: string) => void;

function Num({ label, value, min, max, step = 1, onChange, hint }: { label: string; value: number; min: number; max: number; step?: number; onChange: (v: number) => void; hint?: string }) {
  const [text, setText] = useState(String(value));
  const [prev, setPrev] = useState(value);
  if (prev !== value) { setPrev(value); setText(String(value)); }
  return (
    <label>{label}
      <input type="number" inputMode="numeric" min={min} max={max} step={step} value={text}
        onChange={(e) => {
          setText(e.target.value);
          const v = Number(e.target.value);
          if (e.target.value !== "" && Number.isFinite(v)) onChange(Math.min(max, Math.max(min, v)));
        }}
        onBlur={() => setText(String(value))} />
      {hint && <span className="hint">{hint}</span>}
    </label>
  );
}

function Slider({ label, value, min, max, unit, onChange }: { label: string; value: number; min: number; max: number; unit: string; onChange: (v: number) => void }) {
  return (
    <label className="ved-slider">{label} <b>{value}{unit}</b>
      <input type="range" min={min} max={max} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}

function BlockPanel({ b, doc, change, seats, onDuplicate, onDelete }: {
  b: Block; doc: LayoutDoc; change: Change; seats: GenSeat[]; onDuplicate: () => void; onDelete: () => void;
}) {
  const set = (patch: Partial<Block>, key: string) => change((d) => { Object.assign(d.blocks.find((x) => x.id === b.id)!, patch); }, `${b.id}:${key}`);
  const mine = seats.filter((s) => s.blockId === b.id);
  const removed = mine.filter((s) => s.removed).length;
  const moved = mine.filter((s) => s.moved).length;
  const [aisleText, setAisleText] = useState(b.aisles.map((a) => a + 1).join(", "));
  const [labelsText, setLabelsText] = useState((b.rowLabels ?? []).join(", "));

  return (
    <section>
      <h4>Blok kursi <span className="muted small">· {mine.length - removed} kursi</span></h4>
      <div className="ved-2">
        <Num label="Jumlah baris" value={b.rows} min={1} max={60} onChange={(v) => set({ rows: v }, "rows")} />
        <Num label="Kursi per baris" value={b.seatsPerRow} min={1} max={120} onChange={(v) => set({ seatsPerRow: v }, "spr")} />
      </div>
      <Slider label="Lengkung" value={b.curve} min={0} max={180} unit="°" onChange={(v) => set({ curve: v }, "curve")} />
      <Slider label="Sudut putar" value={Math.round(b.rotation)} min={-180} max={180} unit="°" onChange={(v) => set({ rotation: v }, "rot")} />
      <div className="ved-2">
        <Num label="Jarak kursi" value={b.seatGap} min={26} max={80} onChange={(v) => set({ seatGap: v }, "gap")} />
        <Num label="Jarak baris" value={b.rowGap} min={26} max={100} onChange={(v) => set({ rowGap: v }, "rgap")} />
      </div>
      <label>Lorong setelah kursi ke-
        <input value={aisleText} placeholder="mis. 5, 10" onChange={(e) => {
          setAisleText(e.target.value);
          const list = e.target.value.split(/[,\s]+/).map(Number).filter((n) => Number.isInteger(n) && n >= 1 && n < b.seatsPerRow).map((n) => n - 1);
          set({ aisles: [...new Set(list)].sort((x, y) => x - y) }, "aisles");
        }} />
        <span className="hint">Dihitung dari kiri. Kosongkan kalau tidak ada lorong.</span>
      </label>
      <label className="check"><input type="checkbox" checked={!!b.stagger} onChange={(e) => set({ stagger: e.target.checked }, "stagger")} /> Baris selang-seling (geser ½ kursi)</label>
      {b.curve > 0 && (
        <label className="check"><input type="checkbox" checked={b.spacing === "even"} onChange={(e) => set({ spacing: e.target.checked ? "even" : "radial" }, "spacing")} /> Jarak kursi sama di semua baris (baris belakang tidak melebar)</label>
      )}

      <h5>Nama baris & nomor kursi</h5>
      <div className="ved-2">
        <label>Baris mulai dari<input maxLength={4} value={b.rowStart} onChange={(e) => set({ rowStart: e.target.value.toUpperCase() || "A" }, "rs")} /><span className="hint">A, B, C … atau 1, 2, 3 …</span></label>
        <Num label="Nomor mulai" value={b.numberStart} min={0} max={999} onChange={(v) => set({ numberStart: v }, "ns")} />
      </div>
      <label>Nama baris sendiri (opsional)
        <input value={labelsText} placeholder="mis. AA, BB, CC" onChange={(e) => {
          setLabelsText(e.target.value);
          const list = e.target.value.split(",").map((x) => x.trim().slice(0, 10));
          set({ rowLabels: list.some(Boolean) ? list : null }, "rl");
        }} />
        <span className="hint">Dipisah koma, dari baris depan. Yang kosong memakai urutan otomatis.</span>
      </label>
      <div className="ved-2">
        <label>Arah nomor
          <select value={b.numberDir} onChange={(e) => set({ numberDir: e.target.value as "ltr" | "rtl" }, "nd")}>
            <option value="ltr">Kiri → kanan</option>
            <option value="rtl">Kanan → kiri</option>
          </select>
        </label>
        <label>Bagian (opsional)<input maxLength={40} value={b.section} placeholder="mis. Balkon" onChange={(e) => set({ section: e.target.value }, "sec")} /></label>
      </div>
      <label className="check"><input type="checkbox" checked={b.skipRemoved} onChange={(e) => set({ skipRemoved: e.target.checked }, "skip")} /> Kursi yang dihapus tidak memakai nomor</label>
      <p className="tiny muted" style={{ marginTop: 0 }}>Kiri/kanan dilihat dari arah panggung di gambar. Dua blok boleh memakai huruf baris yang sama kalau bagiannya berbeda atau nomornya tidak bentrok.</p>

      <h5>Kelas kursi</h5>
      <label>Kelas untuk blok ini
        <select value={b.seatClass} onChange={(e) => set({ seatClass: e.target.value }, "cls")}>
          {doc.classes.map((c) => <option key={c.name} value={c.name}>{className(c.name)}</option>)}
        </select>
        <span className="hint">Kursi tertentu bisa diberi kelas lain lewat mode Kursi.</span>
      </label>

      <div className="form-actions">
        <button type="button" className="secondary sm" onClick={onDuplicate}><Icon name="copy" size={14} /> Gandakan</button>
        {(removed > 0 || moved > 0) && (
          <button type="button" className="secondary sm" onClick={() => change((d) => {
            const blk = d.blocks.find((x) => x.id === b.id)!;
            for (const k of Object.keys(blk.overrides)) { const o = { ...blk.overrides[k] }; delete o.removed; delete o.dx; delete o.dy; blk.overrides[k] = o; }
          })}><Icon name="refresh" size={14} /> Pulihkan {removed + moved} kursi</button>
        )}
        <button type="button" className="danger sm" onClick={onDelete}><Icon name="trash" size={14} /> Hapus blok</button>
      </div>
    </section>
  );
}

function SeatsPanel({ seats, doc, locked, onClass, onRemove, onResetPos, onClear }: {
  seats: GenSeat[]; doc: LayoutDoc; locked: Set<string>; onClass: (c: string) => void; onRemove: (removed: boolean) => void; onResetPos: () => void; onClear: () => void;
}) {
  const removed = seats.filter((s) => s.removed).length;
  const lockedN = seats.filter((s) => locked.has(s.key)).length;
  const classes = new Set(seats.map((s) => s.seat_class));
  const names = seats.slice(0, 8).map((s) => `${s.section ? s.section + " " : ""}${s.row_label}${s.seat_number}`).join(", ");
  return (
    <section>
      <h4>{seats.length} kursi dipilih</h4>
      <p className="small muted" style={{ marginTop: 0 }}>{names}{seats.length > 8 ? " …" : ""}</p>
      {lockedN > 0 && <p className="tiny muted"><Icon name="lock" size={12} /> {lockedN} kursi sudah ada di pesanan.</p>}
      <label>Kelas
        <select value={classes.size === 1 ? [...classes][0] : ""} onChange={(e) => e.target.value && onClass(e.target.value)}>
          {classes.size !== 1 && <option value="">(campuran)</option>}
          {doc.classes.map((c) => <option key={c.name} value={c.name}>{className(c.name)}</option>)}
        </select>
      </label>
      <div className="form-actions">
        {removed < seats.length && <button type="button" className="danger sm" onClick={() => onRemove(true)}><Icon name="trash" size={14} /> Hapus kursi</button>}
        {removed > 0 && <button type="button" className="secondary sm" onClick={() => onRemove(false)}><Icon name="refresh" size={14} /> Pulihkan</button>}
        {seats.some((s) => s.moved) && <button type="button" className="secondary sm" onClick={onResetPos}>Kembalikan posisi</button>}
        <button type="button" className="ghost sm" onClick={onClear}>Selesai</button>
      </div>
      <p className="tiny muted">Tarik kursi untuk menggeser (Alt = tanpa magnet). Panah keyboard menggeser 1 langkah, Shift + panah 10.</p>
    </section>
  );
}

function ClassesPanel({ doc, counts, change }: { doc: LayoutDoc; counts: Map<string, number>; change: Change }) {
  function rename(old: string, name: string) {
    const n = name.slice(0, 40);
    if (!n.trim() || doc.classes.some((c) => c.name !== old && c.name.toLowerCase() === n.trim().toLowerCase())) return false;
    change((d) => {
      for (const c of d.classes) if (c.name === old) c.name = n;
      for (const b of d.blocks) {
        if (b.seatClass === old) b.seatClass = n;
        for (const o of Object.values(b.overrides)) if (o.cls === old) o.cls = n;
      }
    }, `cls:${old}`);
    return true;
  }
  function remove(name: string) {
    const other = doc.classes.find((c) => c.name !== name);
    if (!other) return;
    const used = counts.get(name) ?? 0;
    if (used && !window.confirm(`${used} kursi kelas ${className(name)} akan dipindah ke ${className(other.name)}. Lanjut?`)) return;
    change((d) => {
      d.classes = d.classes.filter((c) => c.name !== name);
      for (const b of d.blocks) {
        if (b.seatClass === name) b.seatClass = other.name;
        for (const o of Object.values(b.overrides)) if (o.cls === name) o.cls = other.name;
      }
    });
  }
  function add() {
    let i = doc.classes.length + 1, name = `Kelas ${i}`;
    while (doc.classes.some((c) => c.name === name)) name = `Kelas ${++i}`;
    const color = PALETTE.find((p) => !doc.classes.some((c) => c.color === p)) ?? PALETTE[i % PALETTE.length];
    change((d) => { d.classes.push({ name, color }); });
  }
  return (
    <section>
      <h4>Kelas kursi</h4>
      <p className="tiny muted" style={{ marginTop: 0 }}>Kelas dan harga bawaan gedung ini, dipakai saat membuat jadwal baru. Tiap jadwal tetap bisa mengubah harga, nama, dan menambah kelasnya sendiri.</p>
      {doc.classes.map((c, i) => <ClassRow key={i} name={c.name} color={c.color} price={c.price ?? null} count={counts.get(c.name) ?? 0}
        canDelete={doc.classes.length > 1} onRename={(n) => rename(c.name, n)} onColor={(col) => change((d) => { d.classes.find((x) => x.name === c.name)!.color = col; }, `col:${c.name}`)}
        onPrice={(p) => change((d) => { d.classes.find((x) => x.name === c.name)!.price = p; }, `price:${c.name}`)}
        onDelete={() => remove(c.name)} />)}
      <button type="button" className="secondary sm" onClick={add}><Icon name="plus" size={14} /> Tambah kelas</button>
    </section>
  );
}

function ClassRow({ name, color, price, count, canDelete, onRename, onColor, onPrice, onDelete }: {
  name: string; color: string; price: number | null; count: number; canDelete: boolean;
  onRename: (n: string) => boolean; onColor: (c: string) => void; onPrice: (p: number | null) => void; onDelete: () => void;
}) {
  const [text, setText] = useState(className(name));
  const [prev, setPrev] = useState(name);
  if (prev !== name) { setPrev(name); setText(className(name)); }
  return (
    <div className="ved-class">
      <input type="color" value={color} aria-label={`Warna ${className(name)}`} onChange={(e) => onColor(e.target.value)} />
      <input value={text} maxLength={40} aria-label="Nama kelas" onChange={(e) => { setText(e.target.value); onRename(e.target.value); }} onBlur={() => setText(className(name))} />
      <span className="tiny muted" title="Jumlah kursi">{count}</span>
      {canDelete ? <button type="button" className="ghost sm" aria-label={`Hapus kelas ${className(name)}`} onClick={onDelete}><Icon name="trash" size={13} /></button> : <span />}
      <label className="ved-class-price">Harga bawaan (Rp)
        <input type="number" min={1} step={1} inputMode="numeric" placeholder="kosong = isi saat buat jadwal" value={price ?? ""}
          onChange={(e) => onPrice(e.target.value === "" ? null : Math.max(1, Math.round(Number(e.target.value)) || 1))} />
      </label>
    </div>
  );
}

function TemplateCard({ t, onPick }: { t: Template; onPick: (t: Template) => void }) {
  const d = t.make();
  const seats = generateSeats(d).filter((s) => !s.removed);
  const b = contentBox(seats, d.stage, d.labels);
  return (
    <button type="button" className="ved-template" onClick={() => onPick(t)}>
      <svg viewBox={`${b.x - 20} ${b.y - 20} ${b.w + 40} ${b.h + 40}`} aria-hidden="true">
        {d.stage && <path d={stagePath(d.stage)} className="tpl-stage" />}
        {seats.map((s) => <circle key={s.key} cx={s.x} cy={s.y} r={11} fill={d.classes.find((c) => c.name === s.seat_class)?.color ?? "#3f7a5c"} />)}
      </svg>
      <b>{t.name}{t.real && <span className="tpl-badge">Perkiraan</span>}</b>
      <span className="small muted">{t.desc}</span>
      <span className="tiny muted">{seats.length} kursi</span>
    </button>
  );
}

function TemplatePicker({ onPick }: { onPick: (t: Template) => void }) {
  return (
    <div className="container page">
      <Link href="/admin/cms" className="backlink" style={{ marginTop: "1rem" }}><Icon name="back" size={15} /> Konten</Link>
      <div className="page-head"><div><div className="eyebrow">Gedung baru</div><h1>Mulai dari mana?</h1></div></div>
      <p className="muted">Pilih bentuk awal. Semuanya bisa diubah: jumlah baris dan kursi, lengkung, sudut, lorong, kelas dan harganya, sampai posisi tiap kursi.</p>
      <h3 style={{ marginTop: "1.5rem" }}>Gedung yang sudah ada</h3>
      <p className="small muted" style={{ marginTop: 0 }}>Digambar ulang dari denah publik, jadi masih perkiraan. Cek jumlah dan nomor kursi dengan pihak gedung sebelum dijual.</p>
      <div className="ved-templates">
        {REAL_VENUES.map((t) => <TemplateCard key={t.id} t={t} onPick={onPick} />)}
      </div>
      <h3 style={{ marginTop: "1.8rem" }}>Bentuk umum</h3>
      <div className="ved-templates">
        {TEMPLATES.map((t) => <TemplateCard key={t.id} t={t} onPick={onPick} />)}
      </div>
    </div>
  );
}
