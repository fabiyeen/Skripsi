// Small typed client for the FastAPI backend.

import type { Stage, TextLabel } from "./layout";

// NEXT_PUBLIC_API_URL="/" means the same address as the website (on Vercel /api goes to the backend).
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type SeatStatus = "AVAILABLE" | "HELD" | "BOOKED";

export interface Seat {
  id: string;
  label: string;
  section: string;
  row_label: string;
  seat_number: number;
  seat_class: string;
  price: string;
  status: SeatStatus;
  /** position on the drawn venue map (see lib/layout.ts) */
  x: number;
  y: number;
  rotation: number;
  class_id: string | null;
  class_color: string | null;
}

export interface AdminSeat extends Seat {
  order_code: string | null;
  buyer_name: string | null;
  buyer_email: string | null;
  buyer_phone: string | null;
  checked_in: boolean;
}

export interface ShowSummary {
  id: string;
  event_id: string;
  event_title: string;
  event_description: string | null;
  poster_url: string | null;
  venue_name: string;
  starts_at: string;
  status: string;
  min_price: string | null;
  available: number;
  held: number;
  booked: number;
}

export interface ShowDetail extends ShowSummary {
  seats: Seat[];
  layout: { stage?: Stage | null; labels?: TextLabel[] } | null;
}

export interface ExtraField {
  key: string;
  label: string;
  required: boolean;
}

export interface PublicConfig {
  theater_name: string;
  theater_tagline: string;
  theater_logo_url: string;
  hero_image_url: string;
  contact_whatsapp: string;
  contact_instagram: string;
  contact_email: string;
  hold_minutes: number;
  max_seats_per_order: number;
  currency: string;
  buyer_phone_required: boolean;
  form_extra_fields: ExtraField[];
  payment_gateway: string;
  payment_sandbox: boolean;
}

export interface OrderCreated {
  order_code: string;
  payment_url: string | null;
  hold_expires_at: string;
  total_amount: string;
}

export type TicketStatus = "SENDING" | "SENT" | "FAILED";

export interface Order {
  order_code: string;
  status: string;
  total_amount: string;
  hold_expires_at: string;
  created_at: string;
  paid_at: string | null;
  payment_url: string | null;
  seats: string[];
  show: ShowSummary;
  buyer_name: string;
  // Set while a QRIS payment is waiting. image_path is on the backend (prefix API_URL).
  qris: { image_path: string; gateway_image_url: string | null } | null;
  /** e-ticket email of a paid order */
  ticket_status: TicketStatus | null;
}

export interface AdminOrder {
  id: string;
  order_code: string;
  status: string;
  total_amount: string;
  seats: string[];
  seat_count: number;
  /** tickets of this order scanned at the door */
  checked_in_count: number;
  /** the scan window of the show is over */
  check_in_closed: boolean;
  buyer_name: string;
  buyer_email: string;
  buyer_phone: string | null;
  extra_fields: Record<string, string>;
  created_at: string;
  paid_at: string | null;
  ticket_sent_at: string | null;
  payment_method: string | null;
  ticket_status: TicketStatus | null;
}

export class ApiError extends Error {
  constructor(public status: number, message: string, public body: Record<string, unknown> = {}) {
    super(message);
  }
}

const TOKEN_KEY = "admin_token";
export const getToken = () => (typeof window === "undefined" ? null : localStorage.getItem(TOKEN_KEY));
export const setToken = (t: string | null) =>
  t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY);

export async function api<T>(path: string, init: RequestInit & { admin?: boolean } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (init.admin) {
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store" });
  if (!res.ok) {
    let body: Record<string, unknown> = {};
    try {
      body = await res.json();
    } catch {}
    if (res.status === 401 && init.admin && typeof window !== "undefined") {
      setToken(null);
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- plain module, no router here
      window.location.href = "/admin/login";
    }
    const detail = typeof body.detail === "string" ? body.detail : `Error ${res.status}`;
    throw new ApiError(res.status, detail, body);
  }
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

/** Pictures uploaded in the CMS are stored as "/uploads/..." on the backend; other
 * paths (e.g. /brand/logo.png in frontend/public) or full URLs are used as they are. */
export const mediaUrl = (u: string | null | undefined) =>
  !u ? "" : u.startsWith("/uploads/") ? `${API_URL}${u}` : u;

/** Upload a picture from the admin CMS; returns the URL to save. */
export async function uploadImage(file: File): Promise<string> {
  const body = new FormData();
  body.append("file", file);
  const res = await api<{ url: string }>("/api/admin/uploads", { method: "POST", admin: true, body });
  return res.url;
}

// ---- admin CMS types ---------------------------------------------------------
export interface ClassPrice { seat_class: string; price: string; seats: number; sold_or_held: number; id: string | null; color: string | null }
export interface AdminShowDetail {
  id: string; event_id: string; venue_id: string; venue_name: string; starts_at: string;
  sales_open_at: string | null; sales_close_at: string | null; status: string;
  /** when tickets can be scanned; check_in_custom = set by the admin, else the default window */
  check_in_opens_at: string; check_in_closes_at: string; check_in_custom: boolean; order_count: number; prices: ClassPrice[];
}
export interface AdminEvent {
  id: string; title: string; description: string | null; poster_url: string | null;
  schedule?: { id: string; starts_at: string; status: string }[];
  shows?: AdminShowDetail[] | string[];
}
export interface Venue {
  id: string; name: string; address: string | null; seat_count: number; seat_classes: string[];
  class_colors: Record<string, string | null>; class_prices: Record<string, string>; show_count: number; order_count: number;
}
export interface SiteContent {
  hero_image_url: string; theater_logo_url: string; theater_tagline: string;
  default_seat_prices: Record<string, string>; seat_classes: string[];
  env_defaults: { theater_logo_url: string; theater_tagline: string; default_seat_prices: Record<string, string> };
}

/** ISO time -> value for <input type="datetime-local">, in theatre time (WIB). */
export const toLocalInput = (iso: string | null | undefined) => {
  if (!iso) return "";
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Jakarta", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
};
/** <input type="datetime-local"> value (WIB) -> ISO with offset, or null when empty. */
export const fromLocalInput = (v: string) => (v ? `${v}:00+07:00` : null);

export const rupiah = (v: string | number | null | undefined) =>
  v == null ? "-" : new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 }).format(Number(v));

export const dateTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Jakarta" }) : "-";

// ---- date helpers (Indonesian, theatre local time) -------------------------
const TZ = "Asia/Jakarta";
const fmt = (iso: string, o: Intl.DateTimeFormatOptions) => new Date(iso).toLocaleString("id-ID", { timeZone: TZ, ...o });
export const dayNum = (iso: string) => fmt(iso, { day: "numeric" });
export const monthShort = (iso: string) => fmt(iso, { month: "short" }).replace(".", "");
export const weekday = (iso: string) => fmt(iso, { weekday: "long" });
export const longDate = (iso: string) => fmt(iso, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
export const timeOnly = (iso: string) => `${fmt(iso, { hour: "2-digit", minute: "2-digit" })} WIB`;
