"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, dateTime, rupiah, type ShowSummary } from "@/lib/api";

export default function Home() {
  const [shows, setShows] = useState<ShowSummary[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<ShowSummary[]>("/api/shows").then(setShows).catch((e) => setError(e.message));
  }, []);

  return (
    <>
      <h1>Pertunjukan</h1>
      {error && <p className="error">Gagal memuat: {error}</p>}
      {shows === null && !error && <p className="muted">Memuat…</p>}
      {shows?.length === 0 && <p>Belum ada pertunjukan yang dibuka.</p>}
      <div className="grid">
        {shows?.map((s) => (
          <div className="card" key={s.id}>
            <h3 style={{ marginTop: 0 }}>{s.event_title}</h3>
            <p className="muted" style={{ margin: 0 }}>{dateTime(s.starts_at)} · {s.venue_name}</p>
            <p>Mulai {rupiah(s.min_price)} · sisa {s.available} kursi</p>
            {s.available > 0 ? (
              <Link className="btn" href={`/shows/${s.id}`}>Pilih kursi</Link>
            ) : (
              <span className="badge">Habis</span>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
