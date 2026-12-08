"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import Icon from "@/components/Icon";

/** Buyers look up their order by code (it is in the e-ticket email and on the order page). */
export default function FindOrder() {
  const router = useRouter();
  const [code, setCode] = useState("");
  return (
    <div className="container page narrow">
      <form className="card" onSubmit={(e) => { e.preventDefault(); if (code.trim()) router.push(`/orders/${code.trim().toUpperCase()}`); }}>
        <div className="eyebrow">Cek pesanan</div>
        <h2>Lihat status pesanan Anda</h2>
        <p className="muted">Masukkan kode pesanan yang tertera di halaman pembayaran atau di email e-tiket.</p>
        <label>Kode pesanan
          <input className="mono" required autoCapitalize="characters" placeholder="Contoh: TT7K2M9Q" value={code}
            onChange={(e) => setCode(e.target.value)} style={{ textTransform: "uppercase", letterSpacing: "0.08em" }} />
        </label>
        <button type="submit" className="block"><Icon name="search" size={15} /> Cari pesanan</button>
      </form>
    </div>
  );
}
