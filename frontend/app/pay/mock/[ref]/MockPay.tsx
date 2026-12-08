"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, rupiah } from "@/lib/api";

interface Info { gateway_ref: string; amount: string; status: string; order_code: string }

/** Stand-in for the payment gateway page, used when PAYMENT_GATEWAY=mock.
 * Pressing a button makes the backend send itself a signed webhook, exactly
 * like a real gateway would. */
export default function MockPay({ gatewayRef }: { gatewayRef: string }) {
  const router = useRouter();
  const [info, setInfo] = useState<Info | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Info>(`/api/payments/mock/${gatewayRef}`).then(setInfo).catch((e) => setError(e.message));
  }, [gatewayRef]);

  async function complete(result: "success" | "failure") {
    try {
      await api(`/api/payments/mock/${gatewayRef}/${result}`, { method: "POST" });
      router.push(`/orders/${info?.order_code}`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="card" style={{ maxWidth: 420, margin: "2rem auto", textAlign: "center" }}>
      <p className="muted">SIMULASI PAYMENT GATEWAY (mode demo)</p>
      {info && (
        <>
          <h2>{rupiah(info.amount)}</h2>
          <p>Pesanan {info.order_code}</p>
          {info.status === "PENDING" ? (
            <div className="row" style={{ justifyContent: "center" }}>
              <button onClick={() => complete("success")}>Bayar (berhasil)</button>
              <button className="secondary" onClick={() => complete("failure")}>Simulasikan gagal</button>
            </div>
          ) : (
            <p>Status pembayaran: {info.status}. <a href={`/orders/${info.order_code}`}>Lihat pesanan</a></p>
          )}
        </>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
