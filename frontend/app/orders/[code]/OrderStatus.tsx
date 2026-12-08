"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { CountdownRing } from "@/components/Countdown";
import Icon from "@/components/Icon";
import Stepper from "@/components/Stepper";
import { API_URL, api, dateTime, longDate, rupiah, timeOnly, type Order, type OrderCreated } from "@/lib/api";
import { useConfig } from "@/lib/config";

// Midtrans sandbox QRIS simulator (accounts made after 4 Nov 2024; older ones use /qris/index).
const QRIS_SIMULATOR = "https://simulator.sandbox.midtrans.com/v2/qris/index";

const STATUS: Record<string, { title: string; text: string; tone: "ok" | "warn" | "bad"; icon: string }> = {
  PENDING_PAYMENT: { title: "Menunggu pembayaran", text: "Selesaikan pembayaran sebelum waktu habis. Halaman ini akan berubah otomatis begitu pembayaran masuk.", tone: "warn", icon: "clock" },
  PAID: { title: "Pembayaran berhasil", text: "E-tiket ber-QR code sudah dikirim ke email Anda. Tunjukkan QR code di pintu masuk.", tone: "ok", icon: "check" },
  EXPIRED: { title: "Waktu pembayaran habis", text: "Kursi sudah dilepas. Anda bisa memesan ulang kalau kursi masih tersedia.", tone: "bad", icon: "clock" },
  FAILED: { title: "Pembayaran gagal", text: "Pembayaran tidak berhasil. Anda bisa mencoba lagi selama kursi masih ditahan.", tone: "bad", icon: "x" },
  CANCELLED: { title: "Pesanan dibatalkan", text: "Pesanan ini dibatalkan oleh panitia. Hubungi panitia kalau ada pertanyaan.", tone: "bad", icon: "x" },
  REFUND_REQUIRED: { title: "Perlu pengembalian dana", text: "Pembayaran diterima setelah waktu habis dan kursi sudah terjual. Panitia akan menghubungi Anda untuk refund.", tone: "bad", icon: "alert" },
};

export default function OrderStatus({ code }: { code: string }) {
  const config = useConfig();
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [qrCopied, setQrCopied] = useState(false);

  // check-payment returns the order like GET does, but first asks the gateway whether
  // it was paid. That works even when the gateway's webhook cannot reach us (localhost).
  const load = useCallback(() => {
    api<Order>(`/api/orders/${code}/check-payment`, { method: "POST" }).then(setOrder).catch((e) => setError(e.message));
  }, [code]);

  const waiting = !order || order.status === "PENDING_PAYMENT";
  useEffect(() => {
    load();
    if (!waiting) return;
    const t = setInterval(load, 3000); // poll until payment is detected
    return () => clearInterval(t);
  }, [load, waiting]);

  async function retry() {
    setError("");
    try {
      const res = await api<OrderCreated>(`/api/orders/${code}/pay`, { method: "POST" });
      if (res.payment_url) window.location.href = res.payment_url;
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function copyQrUrl(url: string) {
    navigator.clipboard?.writeText(url).then(() => {
      setQrCopied(true);
      setTimeout(() => setQrCopied(false), 1500);
    });
  }

  function copy() {
    navigator.clipboard?.writeText(order?.order_code ?? "").then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  }

  if (!order) {
    return (
      <div className="container page narrow">
        {error ? (
          <div className="card center">
            <div className="status-icon bad"><Icon name="search" size={28} /></div>
            <h2>Pesanan tidak ditemukan</h2>
            <p className="muted">Periksa lagi kode pesanan Anda.</p>
            <Link href="/orders" className="btn secondary">Cari pesanan lain</Link>
          </div>
        ) : <div className="skeleton" style={{ height: 360 }} />}
      </div>
    );
  }

  const st = STATUS[order.status] ?? { title: order.status, text: "", tone: "warn" as const, icon: "info" };
  const pending = order.status === "PENDING_PAYMENT";
  const paid = order.status === "PAID";

  return (
    <div className="container page narrow">
      <Stepper current={paid ? 3 : 2} />
      <div className="card">
        <div className="status-hero">
          {pending ? (
            <CountdownRing until={order.hold_expires_at} totalMinutes={config?.hold_minutes ?? 10} onDone={load} />
          ) : (
            <div className={`status-icon ${st.tone}`}><Icon name={st.icon} size={30} /></div>
          )}
          <h2 style={{ marginBottom: "0.3rem" }}>{st.title}</h2>
          <p className="muted" style={{ maxWidth: 440, margin: "0 auto" }}>{st.text}</p>
          {pending && order.qris && (
            <div className="qris">
              <div className="eyebrow">Bayar dengan QRIS</div>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={`${API_URL}${order.qris.image_path}`} alt={`QRIS untuk pesanan ${order.order_code}`} width={240} height={240} />
              <p className="small muted" style={{ margin: 0 }}>
                Scan dengan aplikasi e-wallet atau m-banking apa pun. Total <b>{rupiah(order.total_amount)}</b>.
              </p>
              {config?.payment_sandbox && order.qris.gateway_image_url && (
                <div className="notice" style={{ textAlign: "left" }}>
                  <Icon name="info" size={15} />
                  <span>
                    Mode uji coba (sandbox), tidak ada uang sungguhan. Salin URL gambar QR, lalu tempel di{" "}
                    <a href={QRIS_SIMULATOR} target="_blank" rel="noreferrer">QRIS Simulator Midtrans</a> dan tekan Pay.
                    <br />
                    <button className="secondary sm" style={{ marginTop: "0.5rem" }} onClick={() => copyQrUrl(order.qris!.gateway_image_url!)}>
                      {qrCopied ? "Tersalin" : "Salin URL gambar QR"}
                    </button>
                  </span>
                </div>
              )}
            </div>
          )}
          {pending && (
            <div className="row" style={{ justifyContent: "center", marginTop: "1.2rem" }}>
              {order.payment_url && !order.qris && <a className="btn" href={order.payment_url}>Lanjutkan pembayaran <Icon name="arrow" /></a>}
              <button className="secondary" onClick={retry}><Icon name="refresh" size={15} /> {order.qris ? "Buat QR baru" : "Buat ulang link bayar"}</button>
            </div>
          )}
          {order.status === "EXPIRED" && (
            <div style={{ marginTop: "1.2rem" }}><Link className="btn" href={`/shows/${order.show.id}`}>Pesan ulang</Link></div>
          )}
        </div>
        {error && <div className="alert error">{error}</div>}

        <hr className="divider" />
        <div className="row" style={{ alignItems: "center", marginBottom: "0.8rem" }}>
          <div>
            <div className="eyebrow">Kode pesanan</div>
            <div className="mono" style={{ fontSize: "1.3rem", fontWeight: 700, letterSpacing: "0.08em" }}>{order.order_code}</div>
          </div>
          <span className="spacer" />
          <button className="secondary sm" onClick={copy}>{copied ? "Tersalin" : "Salin kode"}</button>
        </div>
        <p className="small muted" style={{ marginTop: 0 }}>Simpan kode ini. Anda bisa membuka halaman ini lagi lewat menu &quot;Cek pesanan&quot;.</p>

        {paid ? (
          <div style={{ marginTop: "1rem" }}>
            {order.seats.map((seat) => (
              <div className="ticket" key={seat}>
                <div className="main">
                  <div className="eyebrow">E-tiket</div>
                  <h3>{order.show.event_title}</h3>
                  <dl>
                    <dt>Tanggal</dt><dd>{longDate(order.show.starts_at)}</dd>
                    <dt>Jam</dt><dd>{timeOnly(order.show.starts_at)}</dd>
                    <dt>Tempat</dt><dd>{order.show.venue_name}</dd>
                    <dt>Nama</dt><dd>{order.buyer_name}</dd>
                  </dl>
                </div>
                <div className="stub">
                  <span className="eyebrow">Kursi</span>
                  <span className="seatno">{seat}</span>
                  <span className="qr" aria-hidden="true" />
                </div>
              </div>
            ))}
            <div className="notice"><Icon name="mail" size={15} /><span>QR code asli ada di email. Gambar di atas hanya ringkasan, bukan tiket masuk. Cek folder Spam kalau email belum terlihat.</span></div>
          </div>
        ) : (
          <dl className="kv" style={{ marginTop: "1rem" }}>
            <dt>Pertunjukan</dt><dd><b>{order.show.event_title}</b></dd>
            <dt>Jadwal</dt><dd>{longDate(order.show.starts_at)}, {timeOnly(order.show.starts_at)}</dd>
            <dt>Tempat</dt><dd>{order.show.venue_name}</dd>
            <dt>Kursi</dt><dd><div className="seat-pills">{order.seats.map((s) => <span className="seat-pill" key={s}>{s}</span>)}</div></dd>
            <dt>Atas nama</dt><dd>{order.buyer_name}</dd>
            <dt>Dipesan</dt><dd>{dateTime(order.created_at)}</dd>
          </dl>
        )}
        <div className="summary"><div className="total" style={{ marginTop: "1rem", marginBottom: 0 }}><span className="muted">Total</span><b>{rupiah(order.total_amount)}</b></div></div>
      </div>
      {config && (config.contact_whatsapp || config.contact_instagram) && (
        <p className="center small muted">
          Ada kendala? Hubungi panitia lewat{" "}
          {config.contact_whatsapp ? <a href={`https://wa.me/${config.contact_whatsapp}?text=${encodeURIComponent(`Halo, saya mau tanya soal pesanan ${order.order_code}`)}`} target="_blank" rel="noreferrer">WhatsApp</a>
            : <a href={`https://instagram.com/${config.contact_instagram}`} target="_blank" rel="noreferrer">@{config.contact_instagram}</a>}
          {" "}dan sebutkan kode pesanan Anda.
        </p>
      )}
    </div>
  );
}
