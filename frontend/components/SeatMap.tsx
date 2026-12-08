"use client";

import type { Seat } from "@/lib/api";

interface Props<S extends Seat> {
  seats: S[];
  selected?: Set<string>;
  onSeatClick?: (seat: S) => void;
  /** admin mode: every seat is clickable, to show who holds it */
  admin?: boolean;
  checkedIn?: (seat: S) => boolean;
}

/** Seat map grouped by section and row. Layout comes from the `seats` table, so a
 * different venue only needs different seat rows in the database. */
export default function SeatMap<S extends Seat>({ seats, selected, onSeatClick, admin, checkedIn }: Props<S>) {
  const sections = new Map<string, Map<string, S[]>>();
  for (const s of seats) {
    if (!sections.has(s.section)) sections.set(s.section, new Map());
    const rows = sections.get(s.section)!;
    if (!rows.has(s.row_label)) rows.set(s.row_label, []);
    rows.get(s.row_label)!.push(s);
  }

  return (
    <div className="seatmap">
      <div className="stage">PANGGUNG</div>
      {[...sections.entries()].map(([section, rows]) => (
        <div key={section} style={{ marginBottom: "1rem" }}>
          {sections.size > 1 && <div className="muted" style={{ textAlign: "center" }}>{section}</div>}
          {[...rows.entries()].map(([row, rowSeats]) => (
            <div className="seatrow" key={row}>
              <span className="rowlabel">{row}</span>
              {rowSeats
                .sort((a, b) => a.seat_number - b.seat_number)
                .map((s) => {
                  const isSel = selected?.has(s.id);
                  const clickable = admin || s.status === "AVAILABLE";
                  const cls = ["seat", s.seat_class, s.status, isSel ? "selected" : "", checkedIn?.(s) ? "checked" : ""].join(" ");
                  return (
                    <button
                      key={s.id}
                      className={cls}
                      disabled={!clickable}
                      title={`${s.label} · ${s.seat_class} · ${s.status}`}
                      onClick={() => onSeatClick?.(s)}
                    >
                      {s.seat_number}
                    </button>
                  );
                })}
              <span className="rowlabel">{row}</span>
            </div>
          ))}
        </div>
      ))}
      <div className="legend">
        <span className="l-av">Tersedia</span>
        <span className="l-vip">VIP</span>
        {!admin && <span className="l-sel">Dipilih</span>}
        <span className="l-held">Sedang dipesan</span>
        <span className="l-booked">Terjual</span>
      </div>
    </div>
  );
}
