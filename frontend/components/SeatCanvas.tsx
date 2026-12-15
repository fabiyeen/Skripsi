"use client";

import { contentBox, rowEndLabels, SEAT_H, SEAT_W, stagePath, type Stage, type TextLabel } from "@/lib/layout";

export interface CanvasSeat {
  id: string; label: string; section: string; row_label: string; seat_number: number;
  x: number; y: number; rotation: number;
}

export interface MapLayout { stage?: Stage | null; labels?: TextLabel[] }

/** Stage, text labels and row names of a drawn venue (shared by every seat map). */
export function MapDecor({ layout, seats }: { layout?: MapLayout | null; seats: CanvasSeat[] }) {
  const stage = layout?.stage;
  return (
    <g aria-hidden="true">
      {stage && (
        <g className="smap-stage">
          <path d={stagePath(stage)} />
          <text x={stage.x} y={stage.y + 4} textAnchor="middle">{stage.label}</text>
        </g>
      )}
      {(layout?.labels ?? []).map((l) => (
        <text key={l.id} className="smap-text" x={l.x} y={l.y} fontSize={l.size ?? 13} textAnchor="middle" dominantBaseline="middle"
          transform={l.rotation ? `rotate(${l.rotation} ${l.x} ${l.y})` : undefined}>{l.text}</text>
      ))}
      {rowEndLabels(seats).map((r) => (
        <text key={r.key} className="smap-row" x={r.x} y={r.y} textAnchor="middle" dominantBaseline="central">{r.text}</text>
      ))}
    </g>
  );
}

/** One seat shape, centred on 0,0 and facing the stage (up). */
export function SeatShape({ number, color }: { number?: number | string; color?: string | null }) {
  return (
    <>
      <rect x={-SEAT_W / 2} y={-SEAT_H / 2} width={SEAT_W} height={SEAT_H} rx={7} style={color ? ({ "--c": color } as React.CSSProperties) : undefined} />
      {number !== undefined && <text y={1} textAnchor="middle" dominantBaseline="central">{number}</text>}
    </>
  );
}

export function viewBoxOf(seats: CanvasSeat[], layout?: MapLayout | null, pad = 30) {
  const b = contentBox(seats, layout?.stage, layout?.labels);
  return { x: b.x - pad, y: b.y - pad, w: b.w + pad * 2, h: b.h + pad * 2 };
}
