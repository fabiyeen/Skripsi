"use client";

import { useRef, useState } from "react";
import AdminNav from "@/components/AdminNav";
import Icon from "@/components/Icon";
import { api, dateTime } from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";

interface Result { ticket_code: string; seat: string; buyer: string; already_checked_in: boolean; checked_in_at: string }
interface Scan { at: number; ok: boolean; text: string }

/** Paste or scan (with a USB/Bluetooth QR scanner, which types like a keyboard)
 * the QR content of an e-ticket. Camera scanning can be added later.
 * Big colours so the door volunteer can read the verdict at a glance. */
export default function CheckIn() {
  const ready = useAdmin();
  const inputRef = useRef<HTMLInputElement>(null);
  const [payload, setPayload] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [history, setHistory] = useState<Scan[]>([]);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!payload.trim()) return;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const r = await api<Result>("/api/admin/tickets/check-in", { method: "POST", admin: true, body: JSON.stringify({ payload }) });
      setResult(r);
      setHistory((h) => [{ at: Date.now(), ok: !r.already_checked_in, text: `${r.seat} · ${r.buyer}${r.already_checked_in ? " (sudah dipakai)" : ""}` }, ...h].slice(0, 8));
    } catch (err) {
      setError((err as Error).message);
      setHistory((h) => [{ at: Date.now(), ok: false, text: `Ditolak: ${(err as Error).message}` }, ...h].slice(0, 8));
    }
    setPayload("");
    setBusy(false);
    inputRef.current?.focus();
  }

  if (!ready) return null;
  const valid = history.filter((h) => h.ok).length;

  return (
    <>
      <AdminNav />
      <div className="container page">
        <div className="scanner">
          <div className="page-head">
            <div>
              <div className="eyebrow">Pintu masuk</div>
              <h1>Check-in penonton</h1>
            </div>
            <span className="spacer" />
            <span className="badge ON_SALE">{valid} masuk di sesi ini</span>
          </div>
          <form className="card" onSubmit={submit}>
            <label>Isi QR e-tiket
              <input ref={inputRef} className="scan-input" autoFocus autoComplete="off" placeholder="Scan atau tempel kode QR…" value={payload}
                onChange={(e) => setPayload(e.target.value)} />
              <span className="hint">Pakai scanner QR USB/Bluetooth (mengetik otomatis), atau tempel isi QR lalu tekan Enter.</span>
            </label>
            <button type="submit" className="block" disabled={busy || !payload.trim()}><Icon name="scan" size={16} /> {busy ? "Memeriksa…" : "Periksa tiket"}</button>

            {result && (
              <div className={`scan-result ${result.already_checked_in ? "used" : "valid"}`} role="status">
                <div className="verdict">{result.already_checked_in ? "SUDAH DIPAKAI" : "SILAKAN MASUK"}</div>
                <div className="seat-big">{result.seat}</div>
                <div>{result.buyer}</div>
                <div className="muted small mono" style={{ marginTop: "0.3rem" }}>{result.ticket_code}</div>
                <div className="muted small">{result.already_checked_in ? "Pertama kali check-in" : "Check-in"} {dateTime(result.checked_in_at)}</div>
              </div>
            )}
            {error && (
              <div className="scan-result invalid" role="alert">
                <div className="verdict">TIDAK VALID</div>
                <p style={{ margin: "0.6rem 0 0" }}>{error}</p>
              </div>
            )}
          </form>

          {history.length > 0 && (
            <section className="card">
              <div className="card-title"><h4 style={{ margin: 0 }}>Scan terakhir</h4></div>
              <ul className="history">
                {history.map((h) => (
                  <li key={h.at}>
                    <span className={h.ok ? "ok" : "error"}><Icon name={h.ok ? "check" : "x"} size={15} /></span>
                    <span style={{ flex: 1 }}>{h.text}</span>
                    <span className="muted tiny">{new Date(h.at).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" })}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </>
  );
}
