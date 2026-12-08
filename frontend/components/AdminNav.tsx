"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { setToken } from "@/lib/api";

export default function AdminNav() {
  const router = useRouter();
  return (
    <div className="row" style={{ marginBottom: "1rem", alignItems: "center" }}>
      <Link href="/admin">Dasbor</Link>
      <Link href="/admin/check-in">Check-in</Link>
      <span style={{ flex: 1 }} />
      <button className="secondary" onClick={() => { setToken(null); router.push("/admin/login"); }}>
        Keluar
      </button>
    </div>
  );
}
