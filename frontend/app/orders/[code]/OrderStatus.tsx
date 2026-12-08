"use client";

import { useCallback, useEffect, useState } from "react";
import Countdown from "@/components/Countdown";
import { api, dateTime, rupiah, type Order, type OrderCreated } from "@/lib/api";

const MESSAGES: Record<string, string> = {
  PENDING_PAYMENT: "Menunggu pembayaran",
  PAID: "Pembayaran berhasil. E-tiket sudah dikirim ke email Anda.",
  EXPIRED: "Waktu pembayaran habis, kursi sudah dilepas.",
  FAILED: "Pembayaran gagal.",
  CANCELLED: "Pesanan dibatalkan.",
  REFUND_REQUIRED: "Pembayaran diterima setelah waktu habis dan kursi sudah terjual. Panitia akan menghubungi Anda untuk refund.",
};

export default function OrderStatus({ code }: { code: string }) {
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Order>(`/api/orders/${code}`).then(setOrder).catch((e) => setError(e.message));
  }, [code]);

  useEffect(() => {
    load();
    const t = setInterval(load, 3000); // poll until the webhook marks it paid
    return () => clearInterval(t);
  }, [load]);

  async function retry() {
    setError("");
    try {
      const res = await api<OrderCreated>(`/api/orders/${code}/pay`, { method: "POST" });
      if (res.payment_url) window.location.href = res.payment_url;
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!order) return <p className="muted">{error || "Memuat…"}</p>;
  const pending = order.status === "PENDING_PAYMENT";

  return (
    <div className="card" style={{ maxWidth: 560 }}>
      <h2 style={{ marginTop: 0 }}>Pesanan {order.order_code}</h2>
      <p><span className={`badge ${order.status}`}>{order.status}</span> {MESSAGES[order.status]}</p>
      <p>
        <b>{order.show.event_title}</b><br />
        {dateTime(order.show.starts_at)} · {order.show.venue_name}<br />
        Kursi {order.seats.join(", ")} · {rupiah(order.total_amount)}<br />
        Atas nama {order.buyer_name}
      </p>
      {pending && (
        <>
          <p>Sisa waktu pembayaran: <Countdown until={order.hold_expires_at} onDone={load} /></p>
          <div className="row">
            {order.payment_url && <a className="btn" href={order.payment_url}>Lanjutkan pembayaran</a>}
            <button className="secondary" onClick={retry}>Buat ulang link pembayaran</button>
          </div>
        </>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
