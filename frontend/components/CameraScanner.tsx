"use client";

import { useEffect, useRef, useState } from "react";
import { loadQrReader } from "@/lib/qr";
import Icon from "./Icon";

const SCAN_EVERY_MS = 120;
const DECODE_SIZE = 640; // px; enough for an e-ticket QR and still quick on a cheap phone
// A phone held in front of the camera is read many times per second. The same QR is only
// checked again after it has been out of sight this long, so a guest who was just let in
// doesn't turn into "SUDAH DIPAKAI" while still holding up the ticket.
const SAME_QR_GAP_MS = 2500;

function cameraError(e: unknown): string {
  switch ((e as Error)?.name) {
    case "NotAllowedError":
      return "Izin kamera ditolak. Izinkan kamera untuk situs ini di pengaturan browser, lalu coba lagi.";
    case "NotFoundError":
      return "Tidak ada kamera di perangkat ini.";
    case "NotReadableError":
    case "AbortError":
      return "Kamera sedang dipakai aplikasi lain. Tutup aplikasi itu, lalu coba lagi.";
    default:
      return "Kamera tidak bisa dibuka. Muat ulang halaman lalu coba lagi, atau tempel isi QR di bawah.";
  }
}

/** Live camera view that reads QR codes and hands each one to `onCode` once.
 * Mounted = camera on, unmounted = camera off. No new code is read until `onCode` settles. */
export default function CameraScanner({ onCode, onError }: { onCode: (text: string) => Promise<void>; onError: (message: string) => void }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [live, setLive] = useState(false);
  const handlers = useRef({ onCode, onError });
  useEffect(() => {
    handlers.current = { onCode, onError };
  });

  useEffect(() => {
    const video = videoRef.current!;
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
    let last = { text: "", seenAt: 0 };
    let stop: (() => void) | null = null;

    function start() {
      if (stop) return;
      let active = true;
      let stream: MediaStream | null = null;
      let timer: ReturnType<typeof setTimeout> | undefined;
      const end = () => {
        active = false;
        clearTimeout(timer);
        stream?.getTracks().forEach((t) => t.stop());
        video.srcObject = null;
        stop = null;
        setLive(false);
      };
      stop = end;

      (async () => {
        try {
          // Browsers hide the camera API on plain http:// addresses other than localhost.
          if (!navigator.mediaDevices?.getUserMedia) {
            end();
            handlers.current.onError("Browser ini tidak memberi akses kamera. Buka situs lewat https:// di Chrome atau Safari.");
            return;
          }
          const [readQr, s] = await Promise.all([
            loadQrReader(),
            navigator.mediaDevices.getUserMedia({
              audio: false,
              video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } },
            }).then((got) => {
              stream = got;
              if (!active) got.getTracks().forEach((t) => t.stop()); // closed while the permission prompt was open
              return got;
            }),
          ]);
          if (!active) return;
          s.getVideoTracks()[0].addEventListener("ended", () => {
            if (!active) return;
            end();
            handlers.current.onError("Kamera terputus. Buka kamera lagi.");
          });
          video.srcObject = s;
          await video.play();
          if (!active) return;
          setLive(true);

          const tick = async () => {
            // Read the centre square, which is exactly what the square preview shows.
            const side = Math.min(video.videoWidth, video.videoHeight);
            if (side > 0) {
              const size = Math.min(side, DECODE_SIZE);
              if (canvas.width !== size) canvas.width = canvas.height = size;
              ctx.drawImage(video, (video.videoWidth - side) / 2, (video.videoHeight - side) / 2, side, side, 0, 0, size, size);
              const text = await readQr(ctx.getImageData(0, 0, size, size));
              if (!active) return;
              if (text) {
                const isNew = text !== last.text || Date.now() - last.seenAt > SAME_QR_GAP_MS;
                last = { text, seenAt: Date.now() };
                if (isNew) {
                  await handlers.current.onCode(text);
                  last.seenAt = Date.now(); // a slow check must not count as "out of sight"
                }
              }
            }
            if (active) timer = setTimeout(tick, SCAN_EVERY_MS);
          };
          tick();
        } catch (e) {
          if (!active) return;
          end();
          handlers.current.onError(cameraError(e));
        }
      })();
    }

    // Phones freeze the camera when the browser goes to the background; reopen it on return.
    const onVisibility = () => { if (document.hidden) stop?.(); else start(); };
    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      stop?.();
    };
  }, []);

  return (
    <div className="camera">
      <video ref={videoRef} muted playsInline aria-label="Tampilan kamera" />
      {live ? <div className="camera-frame" aria-hidden="true" /> : <div className="camera-wait"><Icon name="camera" size={22} /> Membuka kamera…</div>}
    </div>
  );
}
