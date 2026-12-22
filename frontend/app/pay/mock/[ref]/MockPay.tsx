"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Icon from "@/components/Icon";
import { api, rupiah } from "@/lib/api";

interface Info { gateway_ref: string; amount: string; status: string; order_code: string }

// Shown only to make the demo feel like a real checkout; the mock gateway
// ignores the choice. With PAYMENT_GATEWAY=midtrans the buyer sees Midtrans instead.
const METHODS = ["QRIS", "Transfer bank (Virtual Account)", "E-wallet"];

/** Stand-in for the payment gateway page, used when PAYMENT_GATEWAY=mock.
 * Pressing a button makes the backend send itself a signed webhook, exactly
 * like a real gateway would. */
export default function MockPay({ gatewayRef }: { gatewayRef: string }) {
  const router = useRouter();
  const [info, setInfo] = useState<Info | null>(null);
  const [method, setMethod] = useState(METHODS[0]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Info>(`/api/payments/mock/${gatewayRef}`).then(setInfo).catch((e) => setError(e.message));
  }, [gatewayRef]);

  async function complete(result: "success" | "failure") {
    setBusy(true);
    try {
      await api(`/api/payments/mock/${gatewayRef}/${result}`, { method: "POST" });
      router.push(`/orders/${info?.order_code}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="container page">
      <div className="gateway">
        <header><b>Payment Gateway</b><span><Icon name="info" size={13} /> Aman &amp; terenkripsi</span></header>
        <div className="demo">MODE DEMO: simulasi pengganti payment gateway. Tidak ada uang yang ditarik.</div>
        <div className="body">
          {info ? (
            <>
              <div className="muted small">Total pembayaran</div>
              <div className="amount">{rupiah(info.amount)}</div>
              <div className="muted small">Pesanan <b className="mono">{info.order_code}</b></div>
              {info.status === "PENDING" ? (
                <>
                  <div className="methods" role="radiogroup" aria-label="Metode pembayaran">
                    {METHODS.map((m) => (
                      <label key={m} className={`method${m === method ? " on" : ""}`}>
                        <input type="radio" name="method" checked={m === method} onChange={() => setMethod(m)} /> {m}
                      </label>
                    ))}
                  </div>
                  <div className="stack">
                    <button className="block" disabled={busy} onClick={() => complete("success")}>{busy ? "Memproses…" : "Bayar sekarang"}</button>
                    <button className="secondary block" disabled={busy} onClick={() => complete("failure")}>Simulasikan pembayaran gagal</button>
                  </div>
                </>
              ) : (
                <p style={{ marginTop: "1rem" }}>{({ SETTLED: "Pembayaran ini sudah lunas.", FAILED: "Pembayaran ini gagal.", EXPIRED: "Waktu pembayaran ini sudah habis." } as Record<string, string>)[info.status] ?? info.status}{" "}
                  <a href={`/orders/${info.order_code}`} style={{ color: "#1b1b1b" }}>Lihat pesanan</a></p>
              )}
            </>
          ) : !error && <p className="muted">Memuat…</p>}
          {error && <p style={{ color: "#a02a1a" }}>{error}</p>}
        </div>
      </div>
    </div>
  );
}
