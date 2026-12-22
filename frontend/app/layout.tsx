import type { Metadata, Viewport } from "next";
import { Cormorant_Garamond, Inter, Oswald } from "next/font/google";
import { SiteFooter, SiteHeader } from "@/components/SiteChrome";
import { API_URL } from "@/lib/api";
import "./globals.css";

// Serif for headings (like the wordmark on the posters), a condensed face for
// production titles, and a clean sans for body text. Self-hosted by next/font.
const serif = Cormorant_Garamond({ subsets: ["latin"], weight: ["500", "600", "700"], variable: "--font-serif" });
const display = Oswald({ subsets: ["latin"], weight: ["500", "700"], variable: "--font-display" });
const sans = Inter({ subsets: ["latin"], variable: "--font-sans" });

export const metadata: Metadata = {
  title: { default: "Tiket Pertunjukan", template: "%s · Tiket Pertunjukan" },
  description: "Pilih kursi, bayar online, dan terima e-tiket lewat email.",
};

export const viewport: Viewport = { themeColor: "#0b0a08", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="id" className={`${serif.variable} ${display.variable} ${sans.variable}`}>
      <head>
        {/* every page fetches from the backend first thing: open that connection early (helps most on phones) */}
        {API_URL && <link rel="preconnect" href={new URL(API_URL).origin} crossOrigin="anonymous" />}
        {API_URL && <link rel="dns-prefetch" href={new URL(API_URL).origin} />}
      </head>
      <body>
        <a href="#konten" className="skip-link">Lewati ke konten</a>
        <SiteHeader />
        <main id="konten" tabIndex={-1}>{children}</main>
        <SiteFooter />
      </body>
    </html>
  );
}
