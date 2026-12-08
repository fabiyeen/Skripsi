"use client";

import { useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api, dateTime } from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";

interface Result { ticket_code: string; seat: string; buyer: string; already_checked_in: boolean; checked_in_at: string }

/** Paste or scan (with a USB/Bluetooth QR scanner, which types like a keyboard)
 * the QR content of an e-ticket. Camera scanning can be added later. */
export default function CheckIn() {
  const ready = useAdmin();
  const [payload, setPayload] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setResult(null);
    try {
      setResult(await api<Result>("/api/admin/tickets/check-in", { method: "POST", admin: true, body: JSON.stringify({ payload }) }));
    } catch (err) {
      setError((err as Error).message);
    }
    setPayload("");
  }

  if (!ready) return null;
  return (
    <>
      <AdminNav />
      <form className="card" style={{ maxWidth: 480 }} onSubmit={submit}>
        <h2 style={{ marginTop: 0 }}>Check-in penonton</h2>
        <label>Isi QR e-tiket<input autoFocus value={payload} onChange={(e) => setPayload(e.target.value)} /></label>
        <button type="submit">Cek</button>
        {result && (
          <p className={result.already_checked_in ? "error" : "ok"}>
            {result.already_checked_in ? "SUDAH DIPAKAI" : "VALID"}: kursi <b>{result.seat}</b>, {result.buyer}
            <br />check-in {dateTime(result.checked_in_at)}
          </p>
        )}
        {error && <p className="error">{error}</p>}
      </form>
    </>
  );
}
