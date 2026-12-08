"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { BrandMark } from "@/components/Brand";
import { api, setToken } from "@/lib/api";
import { useConfig } from "@/lib/config";

export default function Login() {
  const router = useRouter();
  const config = useConfig();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await api<{ access_token: string }>("/api/admin/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setToken(res.access_token);
      router.push("/admin");
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="curtain login-wrap">
      <form className="login-card" onSubmit={submit}>
        <div className="center" style={{ marginBottom: "1.2rem" }}>
          <div style={{ display: "inline-block", transform: "scale(1.5)", margin: "0.6rem 0 1rem" }}>
            <BrandMark name={config?.theater_name} logo={config?.theater_logo_url} />
          </div>
          <div className="brand-name" style={{ display: "block" }}>{config?.theater_name ?? " "}</div>
          <div className="eyebrow" style={{ color: "var(--muted)", marginTop: "0.3rem" }}>Ruang panitia</div>
        </div>
        <label>Email<input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label>Kata sandi<input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        {error && <div className="alert error">{error}</div>}
        <button type="submit" className="block" disabled={busy}>{busy ? "Masuk…" : "Masuk"}</button>
      </form>
    </div>
  );
}
