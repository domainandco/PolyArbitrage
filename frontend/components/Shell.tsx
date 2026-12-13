"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { api, fetcher } from "@/lib/api";
import { ago } from "@/lib/format";
import type { Category, Stats } from "@/lib/types";

const KEYS = [
  { key: "F1", label: "Markets", href: "/" },
  { key: "F2", label: "Arbitrage", href: "/arbitrage" },
  { key: "F3", label: "Portfolio", href: "/portfolio" },
  { key: "F4", label: "System", href: "/system" },
];

// A bot is healthy when its last successful run is recent relative to its cadence.
const STALE_AFTER: Record<string, number> = { discovery: 1200, updater: 120, archiver: 900, finder: 5400, scanner: 300 };

function useClock() {
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    setNow(new Date());
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  return now;
}

export default function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const search = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState(params.get("q") ?? "");
  const now = useClock();
  const { data: cats } = useSWR<Category[]>("/categories", fetcher, { refreshInterval: 60_000 });
  const { data: stats } = useSWR<Stats>("/stats", fetcher, { refreshInterval: 15_000 });
  const activeCat = pathname === "/" ? params.get("cat") : null;

  useEffect(() => setQ(params.get("q") ?? ""), [params]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const k = KEYS.find((x) => x.key === e.key);
      if (k) {
        e.preventDefault();
        router.push(k.href);
        return;
      }
      const typing = e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement;
      if (e.key === "/" && !typing) {
        e.preventDefault();
        search.current?.focus();
        search.current?.select();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router]);

  function submitSearch(e: React.FormEvent) {
    e.preventDefault();
    const p = new URLSearchParams();
    if (activeCat) p.set("cat", activeCat);
    if (q.trim()) p.set("q", q.trim());
    router.push(`/?${p.toString()}`);
    search.current?.blur();
  }

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    window.location.href = "/login";
  }

  const active = stats?.markets?.active ?? 0;
  const liveArbs = Number(stats?.bots.find((b) => b.name === "scanner")?.stats?.live ?? 0);
  const backfillPct = active ? Math.round(((stats?.history_backfilled ?? 0) / active) * 100) : 0;

  return (
    <div className="grid h-dvh grid-rows-[auto_1fr_auto] overflow-hidden">
      <header className="flex items-center gap-4 border-b border-ink bg-panel px-3 py-1.5">
        <Link href="/" className="flex items-center gap-2 font-sans text-[15px] font-semibold tracking-tight">
          <svg width="18" height="18" viewBox="0 0 32 32" aria-hidden>
            <rect width="32" height="32" rx="3" fill="var(--color-amber)" />
            <path d="M7 22 L13 13 L18 18 L25 9" fill="none" stroke="var(--color-ink)" strokeWidth="3" />
          </svg>
          PolyArbitrage
        </Link>
        <nav className="flex items-center gap-3" aria-label="Main">
          {KEYS.map((k) => {
            const on = k.href === "/" ? pathname === "/" || pathname.startsWith("/market") : pathname.startsWith(k.href);
            return (
              <Link key={k.key} href={k.href} className={`flex items-center gap-1.5 ${on ? "font-semibold" : "text-ink-2 hover:text-ink"}`}>
                <span className="key">{k.key}</span>
                <span className={on ? "underline decoration-2 underline-offset-4" : ""}>{k.label}</span>
                {k.href === "/arbitrage" && liveArbs > 0 && (
                  <span className="num rounded-sm bg-up px-1 text-[11px] font-semibold text-panel" aria-label={`${liveArbs} live`}>
                    {liveArbs}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
        <form onSubmit={submitSearch} className="ml-2 flex flex-1 items-center gap-1.5" role="search">
          <span className="key" aria-hidden>
            /
          </span>
          <input
            ref={search}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && e.currentTarget.blur()}
            placeholder="Search markets"
            aria-label="Search markets"
            className="field w-full max-w-md"
          />
        </form>
        <div className="num flex items-center gap-3 text-ink-2">
          <span title="UTC">{now ? now.toISOString().slice(11, 19) : "--:--:--"} UTC</span>
          <button onClick={logout} className="text-ink-2 underline-offset-4 hover:text-ink hover:underline">
            Sign out
          </button>
        </div>
      </header>

      <div className="grid min-h-0 grid-cols-[13.5rem_1fr]">
        <aside className="min-h-0 overflow-y-auto border-r border-ink bg-panel" aria-label="Categories">
          <div className="border-b border-rule px-3 py-2 font-sans font-semibold">Categories</div>
          <ul>
            <li>
              <Link
                href="/"
                className={`flex justify-between px-3 py-1.5 ${pathname === "/" && !activeCat ? "bg-ink text-panel" : "hover:bg-band"}`}
              >
                <span className="font-sans">All markets</span>
                <span className="num">{active.toLocaleString()}</span>
              </Link>
            </li>
            {cats?.map((c) => (
              <li key={c.slug}>
                <Link
                  href={`/?cat=${c.slug}`}
                  className={`flex justify-between px-3 py-1.5 ${activeCat === c.slug ? "bg-ink text-panel" : "hover:bg-band"}`}
                >
                  <span className="font-sans">{c.name}</span>
                  <span className="num">{c.count.toLocaleString()}</span>
                </Link>
              </li>
            ))}
          </ul>
          <p className="px-3 py-3 font-sans text-[12px] leading-snug text-ink-3">Sports and esports markets are excluded.</p>
        </aside>
        <main className="min-h-0 overflow-y-auto">{children}</main>
      </div>

      <footer className="num flex items-center gap-5 border-t border-ink bg-panel px-3 py-1 text-[12px] text-ink-2">
        {stats?.bots.map((b) => {
          const okAge = b.last_ok_at ? (Date.now() - new Date(b.last_ok_at).getTime()) / 1000 : Infinity;
          const healthy = okAge < (STALE_AFTER[b.name] ?? 900) && !b.last_error;
          return (
            <span key={b.name} className="flex items-center gap-1.5" title={b.last_error ?? `last run ${ago(b.last_run_at)}`}>
              <span className={`inline-block h-2 w-2 rounded-full ${healthy ? "bg-up" : "bg-down"}`} />
              {b.name} {ago(b.last_ok_at)}
            </span>
          );
        })}
        <span className="ml-auto">{active.toLocaleString()} active</span>
        <span>{(stats?.pairs ?? 0).toLocaleString()} pairs</span>
        <span>history {backfillPct}%</span>
      </footer>
    </div>
  );
}
