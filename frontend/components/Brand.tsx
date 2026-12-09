"use client";

import Link from "next/link";
import { mediaUrl } from "@/lib/api";
import { useConfig } from "@/lib/config";

/** Logo slot + wordmark. Shows THEATER_LOGO_URL when set, otherwise the
 * first letter of the theatre name (a placeholder, not the real logo). */
export function BrandMark({ name, logo }: { name?: string; logo?: string }) {
  return (
    <span className="brand-mark" aria-hidden="true">
      {/* eslint-disable-next-line @next/next/no-img-element -- logo path comes from backend settings */}
      {logo ? <img src={mediaUrl(logo)} alt="" /> : (name?.trim()[0] ?? "·")}
    </span>
  );
}

export default function Brand({ href = "/", sub }: { href?: string; sub?: string }) {
  const c = useConfig();
  return (
    <Link href={href} className="brand" aria-label={c?.theater_name ?? "Beranda"}>
      <BrandMark name={c?.theater_name} logo={c?.theater_logo_url} />
      <span style={{ minWidth: 0 }}>
        <span className="brand-name">{c?.theater_name ?? " "}</span>
        {sub && <span className="brand-sub">{sub}</span>}
      </span>
    </Link>
  );
}
