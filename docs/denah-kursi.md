# Seat layout editor and seat classes per show

## For the admin (Konten)

**Gedung & denah kursi → Tambah gedung / Edit denah** opens a full-screen editor.

- Start from a real venue or a general template. **Gedung Kesenian Jakarta** is redrawn from
  public seat plans of shows held there (rows A–T with a centre aisle, side boxes CC/DD,
  balcony BB/AA, Gold/Silver/Bronze, about 470 seats; GKJ is listed at 475). It is an
  approximation: check seat counts and numbers with the venue. Teater Besar and Teater Kecil
  (TIM) are not included: no public seat plan was found (only Teater Besar's capacity,
  1,200 seats over 3 levels). Send a photo of their plan to add them.
- General templates: Kosong, Persegi, Teater melengkung, Tengah + dua sayap, Lantai + balkon.
- **Blok** mode: add straight or curved blocks of rows. Per block: rows, seats per row,
  curve (0–180°), rotation (slider or the gold handle above the block, Shift = 15° steps),
  seat and row spacing, aisles ("Lorong setelah kursi ke-"), staggered rows, row letters
  (start letter or your own list), first seat number, numbering direction, section name,
  default class. Duplicate (Ctrl+D) or delete blocks.
- **Kursi** mode: click / Shift-click / drag a box to select seats. Delete removes them
  (stairs, pillars), drag moves them, the panel changes their class or restores them.
- **Teks**: labels such as "PINTU MASUK" or "BALKON". Click the stage to rename or resize it.
- Undo/redo (Ctrl+Z / Ctrl+Y), mouse wheel zoom, drag empty space to pan, "Pas di layar".
- **Pratinjau pembeli** shows exactly what buyers will see. Duplicate seat labels are marked
  red and block saving.

Venues already in use: a seat that is in any order (or held/sold now) shows a gold dot.
It can be moved but not removed or renumbered (tickets print its label); the server refuses
such a save. New seats are added to every show of the venue. Shows with no orders yet
follow the venue's classes again after a redraw; shows with orders keep their own classes.

**Default prices per class on the venue**: in the editor, "Kelas kursi" has a "Harga bawaan"
per class. A new show is prefilled with it (falling back to the site-wide default prices);
each show can still change it.

**Seat classes per show**: production page → schedule → **Kelas & kursi**. Rename, add,
recolour, re-price and delete classes for that show only, and paint seats into a class
(click or swipe over seats). Held/sold seats keep their class. As before, price changes only
apply to the next buyers; existing orders keep the price they were given.

## Technical notes

- Geometry lives in `frontend/lib/layout.ts` (one source). The backend stores the drawing in
  `venues.layout` (JSONB) and the resulting seats with `x`, `y`, `rotation`, `layout_key`.
  Saving matches seats by `layout_key`, so seat ids, show inventory and orders stay attached.
- `show_classes` (name, colour, price per show) + `show_seats.class_id`. `show_seats.price`
  stays the price a buyer pays (kept equal to the class price), so booking and its
  `SELECT … FOR UPDATE` double-booking protection are unchanged. Layout and class saves lock
  the same `show_seats` rows.
- **Database upgrade is automatic.** On start-up the backend runs
  `ALTER TABLE … ADD COLUMN IF NOT EXISTS …` (`services/layout.py: MIGRATIONS`) and fills
  positions/classes for data made by the previous version (the old rectangular map is
  reproduced exactly, centre aisle included). Safe to run repeatedly; no manual SQL needed.
- Tests: `backend/tests/test_layout.py` (drawn venue → buyer map, duplicate labels, protected
  seats, label swap, per-show classes, upgrade from the old schema).
