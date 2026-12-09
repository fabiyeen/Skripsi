"use client";

/* eslint-disable @next/next/no-img-element -- uploaded pictures come from the backend */
import { useRef, useState } from "react";
import Icon from "./Icon";
import { mediaUrl, uploadImage } from "@/lib/api";

/** Upload / replace / remove one picture. Calls onChange with the new URL (or null);
 * the parent saves it. `shape` only changes the preview frame. */
export default function ImagePicker({ value, onChange, shape = "poster", hint }: {
  value: string | null | undefined;
  onChange: (url: string | null) => void;
  shape?: "poster" | "wide" | "logo";
  hint?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function pick(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      onChange(await uploadImage(file));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <div className={`img-picker shape-${shape}`}>
      <button type="button" className="img-frame" onClick={() => input.current?.click()} disabled={busy}
        aria-label={value ? "Ganti gambar" : "Unggah gambar"}>
        {value ? <img src={mediaUrl(value)} alt="" /> : (
          <span className="img-empty"><Icon name="image" size={26} /><span>{busy ? "Mengunggah…" : "Belum ada gambar"}</span></span>
        )}
      </button>
      <div className="img-actions">
        <button type="button" className="secondary sm" onClick={() => input.current?.click()} disabled={busy}>
          <Icon name="image" size={14} /> {busy ? "Mengunggah…" : value ? "Ganti gambar" : "Unggah gambar"}
        </button>
        {value && <button type="button" className="ghost sm" onClick={() => onChange(null)} disabled={busy}><Icon name="trash" size={14} /> Hapus</button>}
        <span className="hint">{hint ?? "JPG, PNG atau WEBP, maks. 8 MB."}</span>
        {error && <span className="hint" style={{ color: "var(--danger)" }}>{error}</span>}
      </div>
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => pick(e.target.files?.[0])} />
    </div>
  );
}
