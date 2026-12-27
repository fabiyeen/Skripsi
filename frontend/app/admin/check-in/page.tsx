"use client";

import { useRef, useState } from "react";
import AdminNav from "@/components/AdminNav";
import CameraScanner from "@/components/CameraScanner";
import Icon from "@/components/Icon";
import { api, ApiError, dateTime, longDate, timeOnly } from "@/lib/api";
import { useAdmin } from "@/lib/useAdmin";

interface Result { ticket_code: string; seat: string; buyer: string; show_title: string; show_starts_at: string; already_checked_in: boolean; checked_in_at: string }
interface Scan { at: number; ok: boolean; text: string }

const WRONG_TIME: Record<string, string> = { TOO_EARLY: "BELUM WAKTUNYA", TOO_LATE: "SUDAH LEWAT" };

type Verdict = "valid" | "used" | "invalid";

/** Short vibration (Android) and beep, so the volunteer can keep looking at the guest:
 * one high beep = come in, two low beeps = look at the screen. */
function signal(audio: AudioContext | null, verdict: Verdict) {
  const good = verdict === "valid";
  navigator.vibrate?.(good ? 80 : [120, 80, 120]);
  if (!audio) return;
  for (let i = 0; i < (good ? 1 : 2); i++) {
    const osc = audio.createOscillator();
    const gain = audio.createGain();
    const at = audio.currentTime + i * 0.22;
    osc.frequency.value = good ? 880 : 300;
    gain.gain.value = 0.15;
    osc.connect(gain).connect(audio.destination);
    osc.start(at);
    osc.stop(at + 0.14);
  }
}

/** Check an e-ticket's QR with the phone camera, a USB/Bluetooth QR scanner (which types
 * like a keyboard), or by pasting its content.
 * Big colours so the door volunteer can read the verdict at a glance. */
export default function CheckIn() {
  const ready = useAdmin();
  const inputRef = useRef<HTMLInputElement>(null);
  const [payload, setPayload] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<{ verdict: string; text: string } | null>(null);
  const [history, setHistory] = useState<Scan[]>([]);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraError, setCameraError] = useState("");
  const audioRef = useRef<AudioContext | null>(null);

  async function check(code: string): Promise<Verdict | null> {
    if (busyRef.current) return null;
    busyRef.current = true;
    setBusy(true);
    setError(null);
    setResult(null);
    const remember = (ok: boolean, text: string) => setHistory((h) => [{ at: Date.now(), ok, text }, ...h].slice(0, 8));
    try {
      const r = await api<Result>("/api/admin/tickets/check-in", { method: "POST", admin: true, body: JSON.stringify({ payload: code }) });
      setResult(r);
      remember(!r.already_checked_in, `${r.seat} · ${r.buyer}${r.already_checked_in ? " (sudah dipakai)" : ""}`);
      return r.already_checked_in ? "used" : "valid";
    } catch (err) {
      // No answer from the server says nothing about the ticket, so don't call it invalid.
      if (err instanceof ApiError && err.status < 500) {
        const reason = err.body.reason as string | undefined; // set when the ticket is real but for another time
        setError({ verdict: (reason && WRONG_TIME[reason]) || "TIDAK VALID", text: err.message });
        remember(false, reason ? `${err.body.seat} · ${err.body.buyer} (${reason === "TOO_LATE" ? "sudah lewat" : "belum waktunya"})` : `Ditolak: ${err.message}`);
      } else {
        setError({ verdict: "COBA LAGI", text: "Tiket belum diperiksa karena koneksi atau server bermasalah. Scan sekali lagi." });
        remember(false, "Belum diperiksa: koneksi bermasalah");
      }
      return "invalid";
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!payload.trim()) return;
    await check(payload);
    setPayload("");
    inputRef.current?.focus();
  }

  async function onCameraCode(code: string) {
    const verdict = await check(code);
    if (verdict) signal(audioRef.current, verdict);
  }

  function openCamera() {
    // Browsers only allow sound from an AudioContext that was started by a tap.
    audioRef.current ??= typeof AudioContext === "undefined" ? null : new AudioContext();
    audioRef.current?.resume().catch(() => {});
    inputRef.current?.blur(); // hides the phone keyboard
    setCameraError("");
    setCameraOn(true);
  }

  if (!ready) return null;
  const valid = history.filter((h) => h.ok).length;

  const verdict = (
    <>
      {result && (
        <div className={`scan-result ${result.already_checked_in ? "used" : "valid"}`} role="status">
          <div className="verdict">{result.already_checked_in ? "SUDAH DIPAKAI" : "SILAKAN MASUK"}</div>
          <div className="seat-big">{result.seat}</div>
          <div>{result.buyer}</div>
          <div className="small">{result.show_title} · {longDate(result.show_starts_at)}, {timeOnly(result.show_starts_at)}</div>
          <div className="muted small mono" style={{ marginTop: "0.3rem" }}>{result.ticket_code}</div>
          <div className="muted small">{result.already_checked_in ? "Pertama kali check-in" : "Kehadiran dicatat"} {dateTime(result.checked_in_at)}</div>
        </div>
      )}
      {error && (
        <div className="scan-result invalid" role="alert">
          <div className="verdict">{error.verdict}</div>
          <p style={{ margin: "0.6rem 0 0" }}>{error.text}</p>
        </div>
      )}
    </>
  );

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
          <section className="card">
            {cameraOn ? (
              <>
                <CameraScanner onCode={onCameraCode} onError={(m) => { setCameraError(m); setCameraOn(false); }} />
                {/* right under the camera, so it is visible on a phone without scrolling */}
                {result || error ? verdict : (
                  <p className="hint camera-hint" role="status">{busy ? "Memeriksa tiket…" : "Arahkan kamera ke QR di e-tiket penonton."}</p>
                )}
                <button type="button" className="secondary block" onClick={() => setCameraOn(false)}><Icon name="x" size={16} /> Tutup kamera</button>
              </>
            ) : (
              <>
                <button type="button" className="block" onClick={openCamera}><Icon name="camera" size={16} /> Scan dengan kamera</button>
                {cameraError && <p className="alert error camera-error" role="alert">{cameraError}</p>}
              </>
            )}
          </section>

          <form className="card" onSubmit={submit}>
            <label>Isi QR e-tiket
              <input ref={inputRef} className="scan-input" autoFocus autoComplete="off" placeholder="Scan atau tempel kode QR…" value={payload}
                onChange={(e) => setPayload(e.target.value)} />
              <span className="hint">Pakai scanner QR USB/Bluetooth (mengetik otomatis), atau tempel isi QR lalu tekan Enter.</span>
            </label>
            <button type="submit" className="secondary block" disabled={busy || !payload.trim()}><Icon name="scan" size={16} /> {busy ? "Memeriksa…" : "Periksa tiket"}</button>
            {!cameraOn && verdict}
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
