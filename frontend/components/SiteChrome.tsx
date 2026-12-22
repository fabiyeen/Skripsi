"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import Brand from "./Brand";
import Icon from "./Icon";
import { useConfig } from "@/lib/config";

const isAdmin = (p: string | null) => !!p && p.startsWith("/admin");

export function SiteHeader() {
  const path = usePathname();
  if (isAdmin(path)) return null;
  return (
    <header className="site-header">
      <div className="container">
        <Brand />
        <nav className="site-nav" aria-label="Menu utama">
          <Link href="/#jadwal">Jadwal</Link>
          <Link href="/#cara-pesan">Cara pesan</Link>
          <Link href="/#faq">FAQ</Link>
        </nav>
        <Link href="/orders" className="btn secondary sm header-cta" aria-label="Cek pesanan">
          <Icon name="ticket" size={15} /> <span className="lbl">Cek pesanan</span>
        </Link>
      </div>
    </header>
  );
}

export function SiteFooter() {
  const path = usePathname();
  const c = useConfig();
  if (isAdmin(path)) return null;
  return (
    <footer className="site-footer">
      <div className="container">
        <div>
          <Brand />
          <p className="muted small" style={{ marginTop: "0.8rem", maxWidth: "26rem" }}>{c?.theater_tagline}</p>
        </div>
        {(c?.contact_whatsapp || c?.contact_instagram || c?.contact_email) && <div>
          <h4>Hubungi kami</h4>
          <ul>
            {c?.contact_whatsapp && (
              <li><a href={`https://wa.me/${c.contact_whatsapp}`} target="_blank" rel="noreferrer"><Icon name="chat" size={14} /> WhatsApp</a></li>
            )}
            {c?.contact_instagram && (
              <li><a href={`https://instagram.com/${c.contact_instagram}`} target="_blank" rel="noreferrer"><Icon name="camera" size={14} /> @{c.contact_instagram}</a></li>
            )}
            {c?.contact_email && (
              <li><a href={`mailto:${c.contact_email}`}><Icon name="mail" size={14} /> {c.contact_email}</a></li>
            )}
          </ul>
        </div>}
        <div>
          <h4>Tiket</h4>
          <ul>
            <li><Link href="/#jadwal">Jadwal pentas</Link></li>
            <li><Link href="/orders">Cek status pesanan</Link></li>
            <li><Link href="/#faq">Pertanyaan umum</Link></li>
            <li><Link href="/admin" className="muted">Masuk panitia</Link></li>
          </ul>
        </div>
      </div>
    </footer>
  );
}
