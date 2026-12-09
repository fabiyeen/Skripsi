"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import Brand from "./Brand";
import Icon from "./Icon";
import { setToken } from "@/lib/api";

const TABS = [
  { href: "/admin", label: "Dasbor", icon: "grid", match: (p: string) => p === "/admin" || p.startsWith("/admin/shows") },
  { href: "/admin/cms", label: "Konten", icon: "layout", match: (p: string) => p.startsWith("/admin/cms") },
  { href: "/admin/check-in", label: "Check-in", icon: "scan", match: (p: string) => p.startsWith("/admin/check-in") },
];

export default function AdminNav() {
  const router = useRouter();
  const path = usePathname() ?? "";
  return (
    <>
      <div className="admin-top">
        <div className="container">
          <Brand href="/admin" />
          <span className="admin-tag">Panitia</span>
          <span className="spacer" />
          <Link href="/" className="btn ghost sm" target="_blank"><Icon name="external" size={14} /> <span className="hide-sm">Lihat situs</span></Link>
          <button className="secondary sm" onClick={() => { setToken(null); router.push("/admin/login"); }}>
            <Icon name="logout" size={14} /> Keluar
          </button>
        </div>
      </div>
      <nav className="admin-tabs" aria-label="Menu admin">
        <div className="container" style={{ display: "flex", gap: "0.25rem" }}>
          {TABS.map((t) => (
            <Link key={t.href} href={t.href} className={t.match(path) ? "on" : ""}><Icon name={t.icon} size={15} />{t.label}</Link>
          ))}
        </div>
      </nav>
    </>
  );
}
