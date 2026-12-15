"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import Icon from "@/components/Icon";
import Poster from "@/components/Poster";
import { api, mediaUrl, dayNum, longDate, monthShort, rupiah, timeOnly, weekday, type ShowSummary } from "@/lib/api";
import { useConfig } from "@/lib/config";

export default function Home() {
  const config = useConfig();
  const [shows, setShows] = useState<ShowSummary[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<ShowSummary[]>("/api/shows").then(setShows).catch((e) => setError(e.message));
  }, []);

  const featured = shows?.[0];
  const featuredShows = shows?.filter((s) => s.event_id === featured?.event_id) ?? [];
  const firstOpen = featuredShows.find((s) => s.available > 0);
  const minPrice = featuredShows.reduce<number | null>((m, s) => (s.min_price == null ? m : Math.min(m ?? Infinity, Number(s.min_price))), null);

  return (
    <>
      {/* ---------- hero ---------- */}
      <section className={`curtain with-floor hero${config?.hero_image_url ? " has-photo" : ""}`}
        style={config?.hero_image_url ? {
          // picture from Konten > Tampilan situs, under a dark wash so the text stays readable
          backgroundImage: `linear-gradient(90deg, rgba(8,7,5,0.9) 0%, rgba(8,7,5,0.62) 55%, rgba(8,7,5,0.4) 100%), url("${mediaUrl(config.hero_image_url)}")`,
        } : undefined}>
        <div className="container hero-grid">
          <div>
            <div className="eyebrow">{config?.theater_name ?? " "} mempersembahkan</div>
            {featured ? (
              <>
                <h1 className="gold-text">{featured.event_title}</h1>
                {featured.event_description && <p className="lede clamp">{featured.event_description}</p>}
                <div className="hero-meta">
                  <span className="chip"><Icon name="calendar" size={14} />
                    {featuredShows.length > 1 ? `${featuredShows.length} jadwal, mulai ${longDate(featured.starts_at)}` : longDate(featured.starts_at)}
                  </span>
                  <span className="chip"><Icon name="pin" size={14} />{featured.venue_name}</span>
                  {minPrice != null && <span className="chip"><Icon name="ticket" size={14} />Mulai {rupiah(minPrice)}</span>}
                </div>
                <div className="hero-actions">
                  {firstOpen ? (
                    <Link className="btn" href={`/shows/${firstOpen.id}`}>Pilih kursi <Icon name="arrow" /></Link>
                  ) : (
                    <span className="btn" aria-disabled="true">Tiket habis</span>
                  )}
                  <a className="btn secondary" href="#jadwal">Lihat semua jadwal</a>
                </div>
              </>
            ) : (
              <>
                <h1 className="gold-text">{shows === null && !error ? " " : "Nantikan pentas berikutnya"}</h1>
                <p className="lede">
                  {error ? "Jadwal belum bisa dimuat. Coba muat ulang halaman sebentar lagi."
                    : shows === null ? "Memuat jadwal…" : "Belum ada pertunjukan yang dibuka. Ikuti media sosial kami untuk kabar terbaru."}
                </p>
              </>
            )}
          </div>
          <div className="hero-poster">
            {featured ? (
              <Poster title={featured.event_title} url={featured.poster_url} brand={config?.theater_name} date={featured.starts_at} priority />
            ) : (
              <div className="poster skeleton" />
            )}
          </div>
        </div>
      </section>

      {/* ---------- schedule ---------- */}
      <section className="section container" id="jadwal">
        <div className="section-head">
          <div>
            <div className="eyebrow">Jadwal pentas</div>
            <h2>Pilih tanggal menonton</h2>
          </div>
        </div>
        {error && <div className="alert error">Gagal memuat jadwal: {error}</div>}
        {shows === null && !error && [0, 1].map((i) => <div key={i} className="skeleton" style={{ height: 96, marginBottom: 12 }} />)}
        {shows?.length === 0 && <div className="card muted">Belum ada jadwal yang dibuka.</div>}
        {shows?.map((s) => {
          const total = s.available + s.held + s.booked;
          const soldPct = total ? Math.round(((s.booked + s.held) / total) * 100) : 0;
          return (
            <article className="showrow" key={s.id}>
              <div className="date">
                <span className="m">{monthShort(s.starts_at)}</span>
                <span className="d">{dayNum(s.starts_at)}</span>
                <span className="w">{weekday(s.starts_at)}</span>
              </div>
              <div className="body">
                <div>
                  <h3>{s.event_title}</h3>
                  <div className="meta">
                    <span><Icon name="clock" size={13} />{timeOnly(s.starts_at)}</span>
                    <span><Icon name="pin" size={13} />{s.venue_name}</span>
                  </div>
                  <div className={`meter${soldPct >= 80 ? " hot" : ""}`} title={`${soldPct}% terisi`}><span style={{ width: `${soldPct}%` }} /></div>
                  <div className="tiny muted" style={{ marginTop: 4 }}>
                    {s.available === 0 ? "Kursi habis" : soldPct >= 80 ? `Hampir habis, sisa ${s.available} kursi` : `Sisa ${s.available} kursi`}
                  </div>
                </div>
                <div className="side">
                  <div className="price-from">Mulai<b>{rupiah(s.min_price)}</b></div>
                  {s.available > 0 ? (
                    <Link className="btn sm" href={`/shows/${s.id}`}>Pilih kursi</Link>
                  ) : (
                    <span className="badge">Habis</span>
                  )}
                </div>
              </div>
            </article>
          );
        })}
      </section>

      {/* ---------- how to book ---------- */}
      <section className="section container" id="cara-pesan">
        <div className="section-head">
          <div>
            <div className="eyebrow">Cara pesan</div>
            <h2>Tiga langkah, tanpa antre</h2>
          </div>
        </div>
        <div className="steps-3">
          <div className="step-card">
            <h3>Pilih kursi</h3>
            <p>Lihat denah gedung dan pilih sendiri kursi yang kosong. Kursi langsung ditahan untuk Anda.</p>
          </div>
          <div className="step-card">
            <h3>Bayar online</h3>
            <p>Bayar dengan QRIS, transfer bank atau e-wallet{config ? ` dalam ${config.hold_minutes} menit` : ""}. Pembayaran dicek otomatis, tidak perlu kirim bukti transfer.</p>
          </div>
          <div className="step-card">
            <h3>Terima e-tiket</h3>
            <p>E-tiket ber-QR code dikirim ke email Anda begitu pembayaran berhasil. Tunjukkan di pintu masuk.</p>
          </div>
        </div>
      </section>

      {/* ---------- FAQ ---------- */}
      <section className="section container" id="faq">
        <div className="section-head">
          <div>
            <div className="eyebrow">Pertanyaan umum</div>
            <h2>Sebelum Anda bertanya</h2>
          </div>
        </div>
        <div className="faq">
          <details>
            <summary>Berapa lama kursi saya ditahan?</summary>
            <p>Setelah Anda menekan &quot;Pesan &amp; bayar&quot;, kursi ditahan selama {config?.hold_minutes ?? "beberapa"} menit. Kalau pembayaran belum masuk sampai waktu habis, kursi dilepas lagi dan bisa dipesan orang lain.</p>
          </details>
          <details>
            <summary>Apakah saya perlu mengirim bukti transfer?</summary>
            <p>Tidak. Pembayaran diverifikasi otomatis oleh payment gateway. E-tiket langsung terkirim ke email setelah pembayaran berhasil, biasanya dalam hitungan detik.</p>
          </details>
          <details>
            <summary>E-tiket belum masuk ke email saya.</summary>
            <p>Cek folder Spam atau Promosi. Anda juga bisa melihat status pesanan di halaman <Link href="/orders">Cek pesanan</Link> dengan kode pesanan Anda. Kalau status sudah lunas tapi email tetap tidak ada, hubungi panitia.</p>
          </details>
          <details>
            <summary>Berapa kursi yang bisa saya pesan sekaligus?</summary>
            <p>Maksimal {config?.max_seats_per_order ?? "beberapa"} kursi per pesanan. Setiap kursi mendapat QR code sendiri, jadi teman Anda bisa masuk masing-masing.</p>
          </details>
          <details>
            <summary>Bagaimana kalau saya membayar setelah waktu habis?</summary>
            <p>Kalau kursinya masih kosong, pesanan tetap diproses. Kalau kursi sudah dipesan orang lain, panitia akan menghubungi Anda untuk pengembalian dana.</p>
          </details>
        </div>
      </section>
    </>
  );
}
