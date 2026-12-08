// Small typed client for the FastAPI backend.

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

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
}

export interface AdminOrder {
  id: string;
  order_code: string;
  status: string;
  total_amount: string;
  seats: string[];
  buyer_name: string;
  buyer_email: string;
  buyer_phone: string | null;
  extra_fields: Record<string, string>;
  created_at: string;
  paid_at: string | null;
  ticket_sent_at: string | null;
  payment_method: string | null;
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
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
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
