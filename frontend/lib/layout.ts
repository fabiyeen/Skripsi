/**
 * Seat layout drawing (venue editor) -> seats with positions.
 *
 * A drawing is a list of blocks. A block is a group of rows: it can be moved,
 * rotated and curved (rows on concentric arcs around the stage), have aisles, and
 * per-seat changes (dragged, removed, other class). generateSeats() turns the
 * drawing into the flat seat list that is saved to the `seats` table; the backend
 * (services/layout.py) only stores the result, so this file is the one source of
 * the geometry. Units: layout units, 1 unit = 1 px at 100 % zoom.
 */

/** price = default price (rupiah) for new shows in this venue; each show can change it */
export interface LayoutClass { name: string; color: string; price?: number | null }
export interface SeatOverride { dx?: number; dy?: number; removed?: boolean; cls?: string }
export interface Block {
  id: string;
  x: number; y: number;          // centre of the front row
  rotation: number;              // degrees, clockwise
  rows: number;
  seatsPerRow: number;
  seatGap: number;               // between seat centres in a row
  rowGap: number;                // between rows
  curve: number;                 // degrees of arc of the front row; 0 = straight
  /** curved rows: "even" keeps the same seat spacing in every row (back rows span a
   * smaller angle, like most halls); "radial" (older drawings) keeps the angles, so
   * back rows spread out */
  spacing?: "even" | "radial";
  aisles: number[];              // column indexes (0-based) followed by an aisle
  stagger?: boolean;             // every other row shifted half a seat
  rowLabels?: string[] | null;   // custom row names; otherwise from rowStart
  rowStart: string;              // "A" -> A, B, C ... ; "1" -> 1, 2, 3 ...
  numberStart: number;
  numberDir: "ltr" | "rtl";
  skipRemoved: boolean;          // removed seats do not use up a number
  section: string;
  seatClass: string;
  overrides: Record<string, SeatOverride>;  // "row:col"
}
export interface TextLabel { id: string; x: number; y: number; text: string; size?: number; rotation?: number }
export interface Stage { x: number; y: number; w: number; h: number; label: string; shape?: "arc" | "rect" }
export interface LayoutDoc { version: 1; stage: Stage | null; classes: LayoutClass[]; blocks: Block[]; labels: TextLabel[] }

export interface GenSeat {
  key: string; blockId: string; r: number; c: number;
  section: string; row_label: string; seat_number: number; seat_class: string;
  x: number; y: number; rotation: number;
  /** position before the per-seat drag offset, in block-local space */
  lx: number; ly: number;
  removed: boolean; moved: boolean;
}

export const PALETTE = ["#3f7a5c", "#b8923f", "#4f73b3", "#a0527f", "#3f8f8f", "#b0663a", "#7d72b8", "#6f8f3a"];
export const SEAT_W = 26;
export const SEAT_H = 24;
export const AISLE_FACTOR = 0.6;

export const className = (n: string) => (n === "REGULAR" ? "Reguler" : n);

/** A, B, ... Z, AA, AB ... (or 1, 2, 3 ... when the start is a number) */
export function rowName(start: string, i: number): string {
  const s = (start || "A").trim();
  if (/^\d+$/.test(s)) return String(Number(s) + i);
  let n = 0;
  for (const ch of s.toUpperCase()) n = n * 26 + (ch.charCodeAt(0) - 64);
  n += i;
  let out = "";
  while (n > 0) { const m = (n - 1) % 26; out = String.fromCharCode(65 + m) + out; n = Math.floor((n - 1) / 26); }
  return out || "A";
}

export function rowLabelOf(b: Block, r: number): string {
  const custom = b.rowLabels?.[r]?.trim();
  return custom || rowName(b.rowStart, r);
}

/** x of each column of a straight row, centred on 0 (same maths as layout.py). */
export function columnXs(n: number, aisles: number[], gap: number): number[] {
  const xs: number[] = [];
  let x = 0;
  for (let c = 0; c < n; c++) { xs.push(x); x += gap + (aisles.includes(c) ? gap * AISLE_FACTOR : 0); }
  const mid = xs.length ? (xs[0] + xs[xs.length - 1]) / 2 : 0;
  return xs.map((v) => v - mid);
}

const rad = (d: number) => (d * Math.PI) / 180;
export function rotate(x: number, y: number, deg: number): [number, number] {
  const a = rad(deg), c = Math.cos(a), s = Math.sin(a);
  return [x * c - y * s, x * s + y * c];
}

/** Seat position in block-local space (before rotation and drag offsets). */
export function localSeat(b: Block, xs: number[], r: number, c: number): { x: number; y: number; rot: number } {
  let lx = xs[c] + (b.stagger && r % 2 === 1 ? b.seatGap / 2 : 0);
  const span = xs.length > 1 ? xs[xs.length - 1] - xs[0] : 0;
  if (!b.curve || span === 0) return { x: lx, y: r * b.rowGap, rot: 0 };
  // Rows on concentric arcs whose centre lies towards the stage: the front row spans
  // `curve` degrees, the rows behind keep the same angles (radial lines, like a hall).
  const theta = rad(Math.max(1, Math.min(300, b.curve)));
  const r0 = span / theta;
  const radius = r0 + r * b.rowGap;
  const phi = b.spacing === "even" ? lx / radius : lx / r0;
  lx = radius * Math.sin(phi);
  return { x: lx, y: radius * Math.cos(phi) - r0, rot: (-phi * 180) / Math.PI };
}

export function generateBlock(b: Block): GenSeat[] {
  const xs = columnXs(b.seatsPerRow, b.aisles, b.seatGap);
  const out: GenSeat[] = [];
  for (let r = 0; r < b.rows; r++) {
    const row = rowLabelOf(b, r);
    const order = [...Array(b.seatsPerRow).keys()];
    if (b.numberDir === "rtl") order.reverse();
    let n = b.numberStart;
    const numbers = new Map<number, number>();
    for (const c of order) {
      const removed = !!b.overrides[`${r}:${c}`]?.removed;
      numbers.set(c, n);
      if (!(removed && b.skipRemoved)) n++;
    }
    for (let c = 0; c < b.seatsPerRow; c++) {
      const o = b.overrides[`${r}:${c}`] ?? {};
      const p = localSeat(b, xs, r, c);
      const [wx, wy] = rotate(p.x, p.y, b.rotation);
      out.push({
        key: `${b.id}:${r}:${c}`, blockId: b.id, r, c,
        section: b.section, row_label: row, seat_number: numbers.get(c)!, seat_class: o.cls || b.seatClass,
        x: round(b.x + wx + (o.dx ?? 0)), y: round(b.y + wy + (o.dy ?? 0)), rotation: round(p.rot + b.rotation),
        lx: p.x, ly: p.y, removed: !!o.removed, moved: !!(o.dx || o.dy),
      });
    }
  }
  return out;
}

const round = (v: number) => Math.round(v * 10) / 10;

export function generateSeats(doc: LayoutDoc): GenSeat[] {
  return doc.blocks.flatMap(generateBlock);
}

/** Block outline in block-local space, for the selection frame and hit area. */
export function blockBounds(b: Block): { x: number; y: number; w: number; h: number } {
  const xs = columnXs(b.seatsPerRow, b.aisles, b.seatGap);
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let r = 0; r < b.rows; r++) for (let c = 0; c < b.seatsPerRow; c++) {
    const p = localSeat(b, xs, r, c);
    x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x); y0 = Math.min(y0, p.y); y1 = Math.max(y1, p.y);
  }
  if (!isFinite(x0)) return { x: -20, y: -20, w: 40, h: 40 };
  const pad = SEAT_W / 2 + 6;
  return { x: x0 - pad, y: y0 - pad, w: x1 - x0 + pad * 2, h: y1 - y0 + pad * 2 };
}

/** Problems that would make the save fail: the same seat label twice. */
export function duplicateLabels(seats: GenSeat[]): Set<string> {
  const seen = new Map<string, string>();
  const dup = new Set<string>();
  for (const s of seats) {
    if (s.removed) continue;
    const k = `${s.section}|${s.row_label}|${s.seat_number}`;
    const other = seen.get(k);
    if (other) { dup.add(other); dup.add(s.key); } else seen.set(k, s.key);
  }
  return dup;
}

let counter = 0;
export const newId = (p = "b") => `${p}${Date.now().toString(36)}${(counter++).toString(36)}`;

export function newBlock(partial: Partial<Block> = {}): Block {
  return {
    id: newId(), x: 0, y: 0, rotation: 0, rows: 5, seatsPerRow: 10, seatGap: 32, rowGap: 36, curve: 0,
    aisles: [], stagger: false, spacing: "even", rowLabels: null, rowStart: "A", numberStart: 1, numberDir: "ltr", skipRemoved: true,
    section: "", seatClass: "Reguler", overrides: {}, ...partial,
  };
}

export function emptyDoc(): LayoutDoc {
  return {
    version: 1,
    stage: { x: 0, y: -110, w: 380, h: 46, label: "PANGGUNG", shape: "arc" },
    classes: [{ name: "Reguler", color: PALETTE[0] }, { name: "VIP", color: PALETTE[1] }],
    blocks: [], labels: [],
  };
}

/** Starting points for a new venue. */
export interface Template { id: string; name: string; desc: string; make: () => LayoutDoc; venueName?: string; real?: boolean }

/** Remove seats at both outer ends of a row so `perSide` seats remain on each side
 * of a centre aisle (block of 2 x half seats with the aisle after the left half). */
function keepPerSide(b: Block, r: number, half: number, perSide: number) {
  for (let i = 0; i < half - perSide; i++) {
    b.overrides[`${r}:${i}`] = { ...(b.overrides[`${r}:${i}`] ?? {}), removed: true };
    b.overrides[`${r}:${half * 2 - 1 - i}`] = { ...(b.overrides[`${r}:${half * 2 - 1 - i}`] ?? {}), removed: true };
  }
}

/**
 * Gedung Kesenian Jakarta, drawn after public seat plans of shows held there (stage,
 * main floor rows A–T with a centre aisle, side boxes CC and DD along the walls,
 * balcony rows BB and AA at the back). An approximation of about 470 seats (the
 * building is listed at 475): seat counts per row and numbering are estimates, so the
 * admin should check them with the venue and adjust.
 */
function gkj(): LayoutDoc {
  const half = 11;
  const floor = newBlock({
    rows: 20, seatsPerRow: half * 2, aisles: [half - 1], curve: 38, spacing: "even", seatGap: 32, rowGap: 36,
    rowStart: "A", seatClass: "Gold", skipRemoved: true, overrides: {},
  });
  // seats per side, rows A..T (front rows a bit narrower, back rows S and T short)
  const perSide = [9, 10, 10, 10, 10, 10, 10, 10, 11, 11, 11, 11, 11, 11, 11, 11, 11, 10, 6, 4];
  perSide.forEach((n, r) => keepPerSide(floor, r, half, n));
  for (let r = 10; r < 20; r++) for (let c = 0; c < half * 2; c++) {
    const k = `${r}:${c}`;
    floor.overrides[k] = { ...(floor.overrides[k] ?? {}), cls: "Silver" };
  }
  const box = (side: "CC" | "DD", x: number) => newBlock({
    rows: 1, seatsPerRow: 10, aisles: [2, 5], x, y: 330, rotation: side === "CC" ? 90 : -90,
    numberDir: side === "CC" ? "ltr" : "rtl", rowLabels: [side], rowStart: side, seatClass: "Bronze", seatGap: 30,
  });
  const balcony = newBlock({
    rows: 2, seatsPerRow: 28, aisles: [6, 13, 20], curve: 34, spacing: "even", y: 820, rowLabels: ["BB", "AA"],
    rowStart: "BB", seatClass: "Bronze", section: "Balkon",
  });
  return {
    version: 1,
    stage: { x: 0, y: -120, w: 620, h: 52, label: "PANGGUNG", shape: "arc" },
    classes: [
      { name: "Gold", color: "#c9a24a", price: 125000 },
      { name: "Silver", color: "#8f9aa6", price: 100000 },
      { name: "Bronze", color: "#a0663a", price: 75000 },
    ],
    blocks: [floor, box("CC", -470), box("DD", 470), balcony],
    labels: [
      { id: newId("t"), x: 0, y: -62, text: "LANTAI BAWAH", size: 11 },
      { id: newId("t"), x: 0, y: 775, text: "BALKON (LANTAI ATAS)", size: 12 },
    ],
  };
}

/** Real venues. Only venues with a public seat plan to copy from are listed. */
export const REAL_VENUES: Template[] = [
  {
    id: "gkj", name: "Gedung Kesenian Jakarta", venueName: "Gedung Kesenian Jakarta", real: true,
    desc: "Perkiraan ±470 kursi: lantai bawah A–T dengan lorong tengah, loge CC/DD di dinding, balkon BB/AA. Kelas Gold, Silver, Bronze.",
    make: gkj,
  },
];

export const TEMPLATES: Template[] = [
  {
    id: "kosong", name: "Kosong", desc: "Hanya panggung. Tambahkan blok sendiri.",
    make: () => emptyDoc(),
  },
  {
    id: "persegi", name: "Persegi", desc: "8 baris × 12 kursi, lorong di tengah, 2 baris depan VIP.",
    make: () => {
      const d = emptyDoc();
      const b = newBlock({ rows: 8, seatsPerRow: 12, aisles: [5] });
      for (let r = 0; r < 2; r++) for (let c = 0; c < 12; c++) b.overrides[`${r}:${c}`] = { cls: "VIP" };
      d.blocks = [b];
      return d;
    },
  },
  {
    id: "lengkung", name: "Teater melengkung", desc: "10 baris melengkung menghadap panggung, selang-seling.",
    make: () => {
      const d = emptyDoc();
      const b = newBlock({ rows: 10, seatsPerRow: 16, curve: 60, stagger: true, aisles: [3, 11], y: 10 });
      for (let r = 0; r < 3; r++) for (let c = 0; c < 16; c++) b.overrides[`${r}:${c}`] = { cls: "VIP" };
      d.blocks = [b];
      return d;
    },
  },
  {
    id: "sayap", name: "Tengah + dua sayap", desc: "Blok tengah dan dua blok samping yang miring ke panggung.",
    make: () => {
      const d = emptyDoc();
      d.stage!.w = 460;
      d.blocks = [
        newBlock({ rows: 8, seatsPerRow: 10, curve: 24, seatClass: "VIP", rowStart: "A", section: "" }),
        newBlock({ rows: 8, seatsPerRow: 6, x: -300, y: 30, rotation: 24, rowStart: "A", section: "Kiri" }),
        newBlock({ rows: 8, seatsPerRow: 6, x: 300, y: 30, rotation: -24, rowStart: "A", section: "Kanan" }),
      ];
      return d;
    },
  },
  {
    id: "balkon", name: "Lantai + balkon", desc: "Lantai bawah melengkung dan balkon di belakang.",
    make: () => {
      const d = emptyDoc();
      d.classes.push({ name: "Balkon", color: PALETTE[2] });
      d.blocks = [
        newBlock({ rows: 9, seatsPerRow: 14, curve: 40, aisles: [6], y: 0 }),
        newBlock({ rows: 4, seatsPerRow: 18, curve: 50, y: 420, rowStart: "AA", seatClass: "Balkon", section: "Balkon" }),
      ];
      d.labels = [{ id: newId("t"), x: 0, y: 385, text: "BALKON", size: 14 }];
      return d;
    },
  },
];

/** Drawing + seats -> centre and size, for "fit to screen". */
export function contentBox(seats: { x: number; y: number }[], stage: Stage | null | undefined, labels: TextLabel[] = []) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const add = (x: number, y: number) => { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); };
  for (const s of seats) { add(s.x - SEAT_W, s.y - SEAT_W); add(s.x + SEAT_W, s.y + SEAT_W); }
  if (stage) { add(stage.x - stage.w / 2, stage.y - stage.h / 2); add(stage.x + stage.w / 2, stage.y + stage.h / 2); }
  for (const l of labels) { const w = (l.text.length * (l.size ?? 13)) / 2 + 8; add(l.x - w, l.y - 14); add(l.x + w, l.y + 14); }
  if (!isFinite(x0)) return { x: -200, y: -150, w: 400, h: 300 };
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

/** Row name labels at both ends of each row, for the seat maps. */
export function rowEndLabels(seats: { section: string; row_label: string; seat_number: number; x: number; y: number }[]) {
  const groups = new Map<string, typeof seats>();
  for (const s of seats) {
    const k = `${s.section}|${s.row_label}`;
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k)!.push(s);
  }
  const out: { key: string; x: number; y: number; text: string }[] = [];
  for (const [k, g] of groups) {
    if (g.length === 0) continue;
    // order seats along the row: by x, or by y for a row that runs up and down (side boxes)
    const xs = g.map((s) => s.x), ys = g.map((s) => s.y);
    const vertical = Math.max(...ys) - Math.min(...ys) > Math.max(...xs) - Math.min(...xs);
    const sorted = [...g].sort((a, b) => (vertical ? a.y - b.y : a.x - b.x));
    const ends: [typeof sorted[0], typeof sorted[0] | undefined, string][] = [[sorted[0], sorted[1], "a"], [sorted[sorted.length - 1], sorted[sorted.length - 2], "b"]];
    for (const [end, next, side] of ends) {
      let vx = -1, vy = 0;
      if (next) { const dx = end.x - next.x, dy = end.y - next.y, d = Math.hypot(dx, dy) || 1; vx = dx / d; vy = dy / d; }
      else if (side === "b") vx = 1;
      out.push({ key: `${k}|${side}`, x: end.x + vx * 24, y: end.y + vy * 24, text: g[0].row_label });
      if (sorted.length === 1) break;
    }
  }
  return out;
}

/** SVG path of the stage. "arc" = front edge curved towards the audience. */
export function stagePath(s: Stage): string {
  const x0 = s.x - s.w / 2, x1 = s.x + s.w / 2, y0 = s.y - s.h / 2, y1 = s.y + s.h / 2;
  if (s.shape === "rect") return `M${x0},${y0}H${x1}V${y1}H${x0}Z`;
  return `M${x0},${y0}H${x1}V${y1 - s.h * 0.35}Q${s.x},${y1 + s.h * 0.35} ${x0},${y1 - s.h * 0.35}Z`;
}
