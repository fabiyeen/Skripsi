"use client";

import { useEffect, useRef, useState } from "react";
import { API_URL, type SeatStatus } from "./api";

export type LiveState = "connecting" | "live" | "offline";
export type SeatUpdate = { full: boolean; seats: Record<string, SeatStatus> };

/** Listens to /api/shows/{id}/live (Server-Sent Events) and calls `onUpdate` with
 * seat status changes as they happen. Closes the connection while the tab is in the
 * background (saves phone battery and server connections) and reconnects with a full
 * snapshot when it comes back. When the stream can't be opened (old proxy, server
 * full), `fallback` is called every `fallbackMs` instead, so the page still refreshes. */
export function useLiveSeats(showId: string | null, onUpdate: (u: SeatUpdate) => void, fallback: () => void, fallbackMs = 10000) {
  const [state, setState] = useState<LiveState>("connecting");
  const cb = useRef({ onUpdate, fallback });
  useEffect(() => {
    cb.current = { onUpdate, fallback };
  });

  useEffect(() => {
    if (!showId || typeof EventSource === "undefined") return;
    let es: EventSource | null = null;
    let poll: ReturnType<typeof setInterval> | null = null;
    let failures = 0;

    const stopPoll = () => { if (poll) clearInterval(poll); poll = null; };
    const startPoll = () => { if (!poll) poll = setInterval(() => cb.current.fallback(), fallbackMs); };

    const open = () => {
      es?.close();
      es = new EventSource(`${API_URL}/api/shows/${showId}/live`);
      es.addEventListener("seats", (e) => {
        failures = 0;
        stopPoll();
        setState("live");
        cb.current.onUpdate(JSON.parse((e as MessageEvent).data));
      });
      es.addEventListener("closed", () => { es?.close(); setState("offline"); cb.current.fallback(); });
      es.onerror = () => {
        // EventSource retries by itself; after a few failed tries, poll as well.
        // A CLOSED stream (e.g. 404 for a draft show, 503 when full) won't retry at all.
        failures += 1;
        if (failures >= 3 || es?.readyState === EventSource.CLOSED) {
          setState("offline");
          startPoll();
        } else setState("connecting");
      };
    };
    const close = () => { es?.close(); es = null; stopPoll(); };
    const onVisibility = () => {
      if (document.hidden) close();
      else { setState("connecting"); open(); }
    };

    open();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      close();
    };
  }, [showId, fallbackMs]);

  return state;
}

/** setInterval that pauses while the tab is hidden and runs once when it's shown again. */
export function useVisibleInterval(fn: () => void, ms: number, enabled = true) {
  const ref = useRef(fn);
  useEffect(() => {
    ref.current = fn;
  });
  useEffect(() => {
    if (!enabled) return;
    let t: ReturnType<typeof setInterval> | null = null;
    const start = () => { if (!t) t = setInterval(() => ref.current(), ms); };
    const stop = () => { if (t) clearInterval(t); t = null; };
    const onVis = () => { if (document.hidden) stop(); else { ref.current(); start(); } };
    if (!document.hidden) start();
    document.addEventListener("visibilitychange", onVis);
    return () => { stop(); document.removeEventListener("visibilitychange", onVis); };
  }, [ms, enabled]);
}
