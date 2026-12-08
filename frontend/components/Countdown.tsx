"use client";

import { useEffect, useState } from "react";

export default function Countdown({ until, onDone }: { until: string; onDone?: () => void }) {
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
  if (left <= 0) return <b>waktu habis</b>;
  const m = Math.floor(left / 60000);
  const s = Math.floor((left % 60000) / 1000);
  return <b>{m}:{s.toString().padStart(2, "0")}</b>;
}
