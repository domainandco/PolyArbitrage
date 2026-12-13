"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";

function LoginForm() {
  const params = useSearchParams();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/login", { method: "POST", json: { password } });
      const next = params.get("next");
      window.location.href = next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="w-full max-w-sm border border-ink bg-panel">
      <div className="flex items-center gap-2 border-b border-ink px-4 py-2.5">
        <svg width="18" height="18" viewBox="0 0 32 32" aria-hidden>
          <rect width="32" height="32" rx="3" fill="var(--color-amber)" />
          <path d="M7 22 L13 13 L18 18 L25 9" fill="none" stroke="var(--color-ink)" strokeWidth="3" />
        </svg>
        <span className="font-sans text-[15px] font-semibold">PolyArbitrage</span>
      </div>
      <div className="space-y-3 px-4 py-4">
        <label className="block">
          <span className="mb-1 block font-sans text-ink-2">Terminal password</span>
          <input
            type="password"
            autoFocus
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="field w-full"
            required
          />
        </label>
        {error && (
          <p role="alert" className="text-down">
            {error}
          </p>
        )}
        <button className="btn w-full bg-ink! text-panel hover:opacity-90" disabled={busy || !password}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </div>
    </form>
  );
}

export default function LoginPage() {
  return (
    <main className="grid min-h-dvh place-items-center bg-[repeating-linear-gradient(180deg,var(--color-band)_0_66px,var(--color-paper)_66px_132px)] p-4">
      <Suspense>
        <LoginForm />
      </Suspense>
    </main>
  );
}
