import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Tiket Teater",
  description: "Pemesanan tiket teater online",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="id">
      <body>
        <header className="site">
          <Link href="/">🎭 Tiket Teater</Link>
          <Link href="/admin" style={{ fontWeight: 400, fontSize: "0.9rem" }}>Admin</Link>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
