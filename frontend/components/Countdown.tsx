"use client";

import { useEffect, useState } from "react";

function useRemaining(until: string, onDone?: () => void) {
  const [left, setLeft] = useState(() => new Date(until).getTime() - Date.now());
  useEffect(() => {
    const t = setInterval(() => {
      const ms = new Date(until).getTime() - Date.now();
      setLeft(ms);
      if (ms <= 0) {
        clearInterval(t);
        onDone?.();
      }
    }, 1000);
    return () => clearInterval(t);
  }, [until, onDone]);
  return left;
}

const mmss = (ms: number) => `${Math.floor(ms / 60000)}:${Math.floor((ms % 60000) / 1000).toString().padStart(2, "0")}`;

export default function Countdown({ until, onDone }: { until: string; onDone?: () => void }) {
  const left = useRemaining(until, onDone);
  if (left <= 0) return <b>waktu habis</b>;
  return <b>{mmss(left)}</b>;
}

/** Circular timer for the payment hold. `totalMinutes` = HOLD_MINUTES from the backend. */
export function CountdownRing({ until, totalMinutes, onDone }: { until: string; totalMinutes: number; onDone?: () => void }) {
  const left = Math.max(0, useRemaining(until, onDone));
  const r = 58;
  const c = 2 * Math.PI * r;
  const frac = Math.min(1, left / (totalMinutes * 60000));
  return (
    <div className="ring" role="timer" aria-label={`Sisa waktu pembayaran ${mmss(left)}`}>
      <svg width="132" height="132" viewBox="0 0 132 132">
        <circle cx="66" cy="66" r={r} fill="none" stroke="#2a251d" strokeWidth="6" />
        <circle cx="66" cy="66" r={r} fill="none" stroke={frac < 0.2 ? "#ec7a68" : "#c9a24a"} strokeWidth="6" strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - frac)} style={{ transition: "stroke-dashoffset 1s linear" }} />
      </svg>
      <div className="t"><span>{left > 0 ? mmss(left) : "0:00"}<small>SISA WAKTU</small></span></div>
    </div>
  );
}
