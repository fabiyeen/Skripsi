"use client";

/* eslint-disable @next/next/no-img-element -- uploaded pictures come from the backend */
import { useRef, useState } from "react";
import Icon from "./Icon";
import { mediaUrl, uploadImage } from "@/lib/api";

const MAX_SIDE = 2000; // same limit the backend applies; shrinking first makes phone uploads fast

/** Scale big photos down in the browser before uploading: a 12 MP phone photo (5-8 MB)
 * becomes ~400 KB, so the upload takes seconds on mobile data instead of a minute and
 * doesn't hit the 8 MB limit. PNG (logos with transparency) and small files are sent as they are. */
async function shrink(file: File): Promise<File> {
  if (file.type === "image/png" || file.size < 600 * 1024 || typeof createImageBitmap === "undefined") return file;
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bmp.width * scale);
    canvas.height = Math.round(bmp.height * scale);
    canvas.getContext("2d")!.drawImage(bmp, 0, 0, canvas.width, canvas.height);
    bmp.close();
    const blob = await new Promise<Blob | null>((ok) => canvas.toBlob(ok, "image/jpeg", 0.86));
    return blob && blob.size < file.size ? new File([blob], file.name.replace(/\.\w+$/, ".jpg"), { type: "image/jpeg" }) : file;
  } catch {
    return file; // the backend scales it down anyway
  }
}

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
      onChange(await uploadImage(await shrink(file)));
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
