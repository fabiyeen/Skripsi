"use client";

import { Fragment } from "react";
import { rupiah, type Seat } from "@/lib/api";

interface Props<S extends Seat> {
  seats: S[];
  selected?: Set<string>;
  onSeatClick?: (seat: S) => void;
  /** admin mode: every seat is clickable, to show who holds it */
  admin?: boolean;
  checkedIn?: (seat: S) => boolean;
  /** admin mode: the seat currently shown in the detail panel */
  pickedId?: string;
}

const STATUS_ID: Record<string, string> = { AVAILABLE: "tersedia", HELD: "sedang dipesan", BOOKED: "terjual" };

/** Seat map grouped by section and row. Layout comes from the `seats` table, so a
 * different venue only needs different seat rows in the database. Rows with 10 or
 * more seats get a centre aisle so the map reads like a real auditorium. */
export default function SeatMap<S extends Seat>({ seats, selected, onSeatClick, admin, checkedIn, pickedId }: Props<S>) {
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
      <div className="seatmap" role="group" aria-label="Denah kursi">
        <div className="seatmap-inner">
          <div className="stage">PANGGUNG</div>
          {[...sections.entries()].map(([section, rows]) => (
            <div key={section} style={{ marginBottom: "0.8rem" }}>
              {sections.size > 1 && <div className="section-label">{section}</div>}
              {[...rows.entries()].map(([row, rowSeats]) => {
                const sorted = [...rowSeats].sort((a, b) => a.seat_number - b.seat_number);
                const aisleAfter = sorted.length >= 10 ? Math.ceil(sorted.length / 2) : -1;
                return (
                  <div className="seatrow" key={row}>
                    <span className="rowlabel">{row}</span>
                    {sorted.map((s, i) => {
                      const isSel = selected?.has(s.id);
                      const clickable = admin || s.status === "AVAILABLE";
                      const cls = ["seat", s.seat_class, s.status, isSel ? "selected" : "", checkedIn?.(s) ? "checked" : "",
                        admin ? "admin" : "", pickedId === s.id ? "picked" : ""].join(" ");
                      return (
                        <Fragment key={s.id}>
                          {i === aisleAfter && <span className="aisle" />}
                          <button
                            type="button"
                            className={cls}
                            disabled={!clickable}
                            aria-pressed={isSel}
                            aria-label={`Kursi ${s.label}, ${s.seat_class}, ${rupiah(s.price)}, ${STATUS_ID[s.status] ?? s.status}`}
                            title={`${s.label} · ${s.seat_class} · ${rupiah(s.price)}`}
                            onClick={() => onSeatClick?.(s)}
                          >
                            {s.seat_number}
                          </button>
                        </Fragment>
                      );
                    })}
                    <span className="rowlabel">{row}</span>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <div className="scroll-hint">Geser denah ke kiri/kanan untuk melihat semua kursi</div>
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
