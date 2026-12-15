"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import Icon from "./Icon";
import { rupiah, type Seat } from "@/lib/api";
import type { LiveState } from "@/lib/useLiveSeats";

interface Props<S extends Seat> {
  seats: S[];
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
}

const STATUS_ID: Record<string, string> = { AVAILABLE: "tersedia", HELD: "sedang dipesan", BOOKED: "terjual" };

/** "Langsung" badge: the map updates by itself while it's on. */
export function LiveBadge({ state }: { state: LiveState }) {
  const text = state === "live" ? "Langsung" : state === "connecting" ? "Menyambung…" : "Diperbarui berkala";
  const title = state === "live" ? "Denah berubah sendiri begitu ada kursi yang dipesan orang lain" : undefined;
  return <span className={`live-badge ${state}`} title={title}><i aria-hidden="true" />{text}</span>;
}

/** Arrow keys move between seats (like a grid), so keyboard users don't tab through
 * every seat. Each row is a [data-row] element containing the seat buttons. */
function onArrowKeys(e: React.KeyboardEvent<HTMLDivElement>) {
  const keys = ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"];
  const el = e.target as HTMLElement;
  if (!keys.includes(e.key) || !el.classList.contains("seat")) return;
  e.preventDefault();
  const row = el.closest("[data-row]")!;
  const inRow = [...row.querySelectorAll<HTMLButtonElement>("button.seat")];
  const i = inRow.indexOf(el as HTMLButtonElement);
  let target: HTMLButtonElement | undefined;
  if (e.key === "ArrowLeft") target = inRow[i - 1];
  else if (e.key === "ArrowRight") target = inRow[i + 1];
  else {
    const rows = [...e.currentTarget.querySelectorAll("[data-row]")];
    const next = rows[rows.indexOf(row) + (e.key === "ArrowDown" ? 1 : -1)];
    const seats = next ? [...next.querySelectorAll<HTMLButtonElement>("button.seat")] : [];
    // same position across, measured from the centre of the seat
    const x = el.getBoundingClientRect().left;
    target = seats.sort((a, b) => Math.abs(a.getBoundingClientRect().left - x) - Math.abs(b.getBoundingClientRect().left - x))[0];
  }
  target?.focus();
}

/** Seat map grouped by section and row. Layout comes from the `seats` table, so a
 * different venue only needs different seat rows in the database. Rows with 10 or
 * more seats get a centre aisle so the map reads like a real auditorium. */
export default function SeatMap<S extends Seat>({ seats, selected, onSeatClick, admin, checkedIn, pickedId, flash, live }: Props<S>) {
  const [zoom, setZoom] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  // after zooming in, start in the middle of the hall (where most people sit)
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2;
  }, [zoom]);
  const sections = new Map<string, Map<string, S[]>>();
  const prices = new Map<string, string>();
  for (const s of seats) {
    if (!sections.has(s.section)) sections.set(s.section, new Map());
    const rows = sections.get(s.section)!;
    if (!rows.has(s.row_label)) rows.set(s.row_label, []);
    rows.get(s.row_label)!.push(s);
    if (!prices.has(s.seat_class)) prices.set(s.seat_class, s.price);
  }
  const hasVip = prices.has("VIP");

  return (
    <div>
      <div className="seatmap-tools">
        {live && <LiveBadge state={live} />}
        <span className="spacer" />
        <button type="button" className="ghost sm zoom-toggle" aria-pressed={zoom} onClick={() => setZoom(!zoom)}>
          <Icon name={zoom ? "minus" : "plus"} size={14} /> {zoom ? "Perkecil" : "Perbesar"} denah
        </button>
      </div>
      <div ref={scroller} className={`seatmap${zoom ? " zoomed" : ""}`} role="group" aria-label="Denah kursi. Gunakan tombol panah untuk berpindah kursi." onKeyDown={onArrowKeys}>
        <div className="seatmap-inner">
          <div className="stage" aria-hidden="true">PANGGUNG</div>
          {[...sections.entries()].map(([section, rows]) => (
            <div key={section} style={{ marginBottom: "0.8rem" }}>
              {sections.size > 1 && <div className="section-label">{section}</div>}
              {[...rows.entries()].map(([row, rowSeats]) => {
                const sorted = [...rowSeats].sort((a, b) => a.seat_number - b.seat_number);
                const aisleAfter = sorted.length >= 10 ? Math.ceil(sorted.length / 2) : -1;
                return (
                  <div className="seatrow" key={row} data-row={row}>
                    <span className="rowlabel" aria-hidden="true">{row}</span>
                    {sorted.map((s, i) => {
                      const isSel = selected?.has(s.id);
                      const clickable = admin || s.status === "AVAILABLE";
                      const cls = ["seat", s.seat_class, s.status, isSel ? "selected" : "", checkedIn?.(s) ? "checked" : "",
                        admin ? "admin" : "", pickedId === s.id ? "picked" : "", flash?.has(s.id) ? "flash" : ""].join(" ");
                      return (
                        <Fragment key={s.id}>
                          {i === aisleAfter && <span className="aisle" />}
                          <button
                            type="button"
                            className={cls}
                            // stays focusable when taken, so arrow keys can pass over it and screen readers hear why
                            aria-disabled={!clickable}
                            aria-pressed={admin ? undefined : !!isSel}
                            aria-label={`Kursi ${s.label}, ${s.seat_class === "REGULAR" ? "Reguler" : s.seat_class}, ${rupiah(s.price)}, ${STATUS_ID[s.status] ?? s.status}${isSel ? ", dipilih" : ""}`}
                            title={`${s.label} · ${s.seat_class === "REGULAR" ? "Reguler" : s.seat_class} · ${rupiah(s.price)}`}
                            onClick={() => clickable && onSeatClick?.(s)}
                          >
                            {s.seat_number}
                          </button>
                        </Fragment>
                      );
                    })}
                    <span className="rowlabel" aria-hidden="true">{row}</span>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <div className="scroll-hint">{zoom ? "Geser denah ke kiri/kanan untuk melihat semua kursi" : "Kursi terlalu kecil? Tekan “Perbesar denah”"}</div>
      <div className="legend">
        <span><i className="l-av" />{hasVip ? "Reguler" : "Tersedia"}</span>
        {hasVip && <span><i className="l-vip" />VIP</span>}
        {!admin && <span><i className="l-sel" />Pilihan Anda</span>}
        <span><i className="l-held" />Sedang dipesan</span>
        <span><i className="l-booked" />Terjual</span>
        {admin && <span><i className="l-chk" />Sudah check-in</span>}
      </div>
      {!admin && prices.size > 0 && (
        <div className="price-legend">
          {[...prices.entries()].map(([cls, p]) => (
            <span className="pl" key={cls}>{cls === "REGULAR" ? "Reguler" : cls}<b>{rupiah(p)}</b></span>
          ))}
        </div>
      )}
    </div>
  );
}
