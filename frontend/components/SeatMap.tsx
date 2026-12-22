"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Icon from "./Icon";
import { MapDecor, SeatShape, viewBoxOf, type MapLayout } from "./SeatCanvas";
import { rupiah, type Seat } from "@/lib/api";
import { className } from "@/lib/layout";
import type { LiveState } from "@/lib/useLiveSeats";

interface Props<S extends Seat> {
  seats: S[];
  /** stage and text labels of the venue drawing */
  layout?: MapLayout | null;
  selected?: Set<string>;
  onSeatClick?: (seat: S) => void;
  /** admin mode: every seat is clickable, to show who holds it */
  admin?: boolean;
  checkedIn?: (seat: S) => boolean;
  /** admin mode: the seat currently shown in the detail panel */
  pickedId?: string;
  /** seats whose status just changed (live update); they glow briefly */
  flash?: Set<string>;
  /** connection state of the live seat feed, shown as a small badge */
  live?: LiveState;
  /** editor preview: no prices, no status legend */
  preview?: boolean;
}

const STATUS_ID: Record<string, string> = { AVAILABLE: "tersedia", HELD: "sedang dipesan", BOOKED: "terjual" };

/** "Langsung" badge: the map updates by itself while it's on. */
export function LiveBadge({ state }: { state: LiveState }) {
  const text = state === "live" ? "Langsung" : state === "connecting" ? "Menyambung…" : "Diperbarui berkala";
  const title = state === "live" ? "Denah berubah sendiri begitu ada kursi yang dipesan orang lain" : undefined;
  return <span className={`live-badge ${state}`} title={title}><i aria-hidden="true" />{text}</span>;
}

/** Arrow keys jump to the nearest seat in that direction on the drawn map, so
 * keyboard users don't tab through every seat. */
function nearest<S extends Seat>(seats: S[], from: S, key: string): S | undefined {
  const dir = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[key];
  if (!dir) return undefined;
  let best: S | undefined, score = Infinity;
  for (const s of seats) {
    if (s.id === from.id) continue;
    const dx = s.x - from.x, dy = s.y - from.y;
    const along = dx * dir[0] + dy * dir[1];
    const across = Math.abs(dx * dir[1] - dy * dir[0]);
    if (along <= 4 || across > along * 1.5) continue;
    const sc = along + across * 2;
    if (sc < score) { score = sc; best = s; }
  }
  return best;
}

/** The venue exactly as the admin drew it (rows, curves, angles, aisles), with each
 * seat class in its own colour. Fits the screen; "Perbesar" makes it bigger and
 * scrollable for phones. */
export default function SeatMap<S extends Seat>({ seats, layout, selected, onSeatClick, admin, checkedIn, pickedId, flash, live, preview }: Props<S>) {
  const [zoom, setZoom] = useState(false);
  const [boxW, setBoxW] = useState(0);
  // The map may use at most this much of the screen height when not zoomed, so a
  // deep hall (many rows) shrinks to fit instead of being cut off at the bottom.
  const [maxH, setMaxH] = useState(() => (typeof window === "undefined" ? 0 : window.innerHeight * 0.72));
  useEffect(() => {
    const onResize = () => setMaxH(window.innerHeight * 0.72);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  const scroller = useRef<HTMLDivElement>(null);
  const vb = viewBoxOf(seats, layout);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBoxW(el.clientWidth));
    ro.observe(el);
    setBoxW(el.clientWidth);
    return () => ro.disconnect();
  }, []);
  // after zooming in, start in the middle of the hall (where most people sit)
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2;
  }, [zoom]);

  // Fit the whole hall on screen: as wide as the box, as tall as maxH, and never a
  // small hall blown up past 1.5x on a wide screen.
  const fitW = Math.max(160, Math.min(boxW || vb.w, vb.w * 1.5, maxH ? (maxH * vb.w) / vb.h : Infinity));
  const width = zoom ? Math.max(vb.w * 1.25, fitW * 1.8) : fitW;
  // offer zoom only when it would make the seats noticeably bigger
  const canZoom = zoom || fitW < vb.w * 1.1;

  const classes = new Map<string, { price: string; color: string | null }>();
  for (const s of seats) {
    const c = classes.get(s.seat_class);
    if (!c || Number(s.price) < Number(c.price)) classes.set(s.seat_class, { price: s.price, color: s.class_color });
  }
  const byId = new Map(seats.map((s) => [s.id, s]));

  function onKey(e: React.KeyboardEvent<SVGSVGElement>) {
    const id = (e.target as Element).getAttribute?.("data-id");
    const from = id ? byId.get(id) : undefined;
    if (!from) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (admin || from.status === "AVAILABLE") onSeatClick?.(from);
      return;
    }
    const to = nearest(seats, from, e.key);
    if (e.key.startsWith("Arrow")) e.preventDefault();
    if (to) (e.currentTarget.querySelector(`[data-id="${to.id}"]`) as SVGElement | null)?.focus();
  }

  return (
    <div>
      <div className="seatmap-tools">
        {live && <LiveBadge state={live} />}
        <span className="spacer" />
        {canZoom && (
          <button type="button" className="ghost sm zoom-toggle" aria-pressed={zoom} onClick={() => setZoom(!zoom)}>
            <Icon name={zoom ? "minus" : "plus"} size={14} /> {zoom ? "Perkecil" : "Perbesar"} denah
          </button>
        )}
      </div>
      <div ref={scroller} className={`seatmap${zoom ? " zoomed" : ""}`}>
        <svg className="smap" viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`} width={width} height={(width * vb.h) / vb.w}
          role="group" aria-label="Denah kursi. Gunakan tombol panah untuk berpindah kursi, Enter untuk memilih." onKeyDown={onKey}>
          <MapDecor layout={layout} seats={seats} />
          {seats.map((s) => {
            const isSel = selected?.has(s.id);
            const clickable = admin || s.status === "AVAILABLE";
            const cls = ["smap-seat", s.status, isSel ? "selected" : "", checkedIn?.(s) ? "checked" : "",
              admin ? "admin" : "", pickedId === s.id ? "picked" : "", flash?.has(s.id) ? "flash" : ""].join(" ");
            const name = s.label; // already includes the section, e.g. "Balkon A1"
            return (
              <g key={s.id} data-id={s.id} className={cls} transform={`translate(${s.x} ${s.y}) rotate(${s.rotation})`}
                role="button" tabIndex={0}
                // stays focusable when taken, so arrow keys can pass over it and screen readers hear why
                aria-disabled={!clickable} aria-pressed={admin ? undefined : !!isSel}
                aria-label={`Kursi ${name}, ${className(s.seat_class)}, ${rupiah(s.price)}, ${STATUS_ID[s.status] ?? s.status}${isSel ? ", dipilih" : ""}`}
                onClick={() => clickable && onSeatClick?.(s)}>
                <title>{`${name} · ${className(s.seat_class)} · ${rupiah(s.price)}`}</title>
                <SeatShape number={s.seat_number} color={s.class_color} />
                {isSel && <g className="smap-tick" transform="translate(11 -10)"><circle r={5.5} /><path d="M-2.6 0l1.8 1.8 3.4-3.6" /></g>}
                {s.status === "BOOKED" && !admin && <line x1={-8} y1={0} x2={8} y2={0} />}
              </g>
            );
          })}
        </svg>
      </div>
      {canZoom && <div className="scroll-hint">{zoom ? "Geser denah untuk melihat semua kursi" : "Kursi terlalu kecil? Tekan “Perbesar denah”"}</div>}
      <div className="legend">
        {[...classes.entries()].sort((a, b) => Number(b[1].price) - Number(a[1].price)).map(([name, c]) => (
          <span key={name}><i className="l-class" style={{ "--c": c.color ?? "#3f7a5c" } as React.CSSProperties} />{className(name)}{!admin && !preview && <b>{rupiah(c.price)}</b>}</span>
        ))}
        {!preview && <>
          {!admin && <span><i className="l-sel" />Pilihan Anda</span>}
          <span><i className="l-held" />Sedang dipesan</span>
          <span><i className="l-booked" />Terjual</span>
        </>}
        {admin && <span><i className="l-chk" />Sudah check-in</span>}
      </div>
    </div>
  );
}
