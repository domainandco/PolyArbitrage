"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { fetcher } from "@/lib/api";
import { cents, compact, corrPct, date, signed, tone, until } from "@/lib/format";
import type { Category, Market } from "@/lib/types";

const SORTS = [
  { id: "correlated", label: "Most correlated" },
  { id: "deadline", label: "Closest deadline" },
  { id: "maxcorr", label: "Strongest correlation" },
  { id: "volume", label: "24h volume" },
  { id: "new", label: "Newest" },
] as const;

const PAGE = 100;

export default function MarketsPage() {
  const router = useRouter();
  const params = useSearchParams();
  const cat = params.get("cat");
  const q = params.get("q");
  const sort = params.get("sort") ?? "correlated";
  const page = Number(params.get("page") ?? "0");
  const [sel, setSel] = useState(0);
  const body = useRef<HTMLTableSectionElement>(null);

  const qs = new URLSearchParams({ sort, limit: String(PAGE), offset: String(page * PAGE) });
  if (cat) qs.set("category", cat);
  if (q) qs.set("q", q);
  const { data, error, isLoading } = useSWR<{ total: number; items: Market[] }>(`/markets?${qs}`, fetcher, {
    refreshInterval: 30_000,
    keepPreviousData: true,
  });
  const { data: cats } = useSWR<Category[]>("/categories", fetcher);
  const title = cats?.find((c) => c.slug === cat)?.name ?? "All markets";
  const items = data?.items ?? [];

  function setParam(k: string, v: string | null) {
    const p = new URLSearchParams(params.toString());
    if (v === null) p.delete(k);
    else p.set(k, v);
    if (k !== "page") p.delete("page");
    router.push(`/?${p}`);
  }

  useEffect(() => setSel(0), [cat, q, sort, page]);

  // Arrow keys move the selection, Enter opens the market.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return;
      if (e.key === "ArrowDown" || e.key === "j") {
        e.preventDefault();
        setSel((s) => Math.min(s + 1, items.length - 1));
      } else if (e.key === "ArrowUp" || e.key === "k") {
        e.preventDefault();
        setSel((s) => Math.max(s - 1, 0));
      } else if (e.key === "Enter" && items[sel]) {
        router.push(`/market/${items[sel].id}`);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [items, sel, router]);

  useEffect(() => {
    body.current?.children[sel]?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  const now = Date.now();

  return (
    <div className="flex min-h-full flex-col">
      <div className="sticky top-0 z-10 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-ink bg-paper px-3 py-2">
        <h1 className="panel-title text-[16px]">{title}</h1>
        <span className="num text-ink-2">
          {total.toLocaleString()} markets{q ? ` matching “${q}”` : ""}
        </span>
        {q && (
          <button className="text-signal underline underline-offset-2" onClick={() => setParam("q", null)}>
            Clear search
          </button>
        )}
        <div className="seg ml-auto font-sans" role="group" aria-label="Sort markets">
          {SORTS.map((s) => (
            <button key={s.id} aria-pressed={sort === s.id} onClick={() => setParam("sort", s.id)}>
              {s.label}
            </button>
          ))}
        </div>
      </div>

      {error ? (
        <p className="p-4 text-down">Couldn’t load markets: {error.message}</p>
      ) : (
        <table className="w-full border-collapse">
          <thead className="sticky top-[45px] z-[5] bg-paper">
            <tr>
              <th className="th w-10 text-right">#</th>
              <th className="th">Market</th>
              <th className="th text-right" title="Price of the first outcome, in cents">Yes ¢</th>
              <th className="th text-right">24h</th>
              <th className="th text-right" title="Markets whose price history correlates above the threshold">Correlated</th>
              <th className="th text-right" title="Strongest price correlation with another market">Max corr</th>
              <th className="th text-right">Deadline</th>
              <th className="th text-right">Vol 24h</th>
              <th className="th text-right">Liquidity</th>
            </tr>
          </thead>
          <tbody ref={body} className="greenbar num">
            {items.map((m, i) => (
              <tr
                key={m.id}
                aria-selected={i === sel}
                onClick={() => router.push(`/market/${m.id}`)}
                onMouseEnter={() => setSel(i)}
                className="cursor-pointer"
              >
                <td className="td text-right text-ink-3">{page * PAGE + i + 1}</td>
                <td className="td max-w-0 w-full">
                  <div className="truncate font-sans text-[14px]" title={m.question}>
                    {m.question}
                  </div>
                  {m.event_title && m.event_title !== m.question && (
                    <div className="truncate font-sans text-[12px] text-ink-3">{m.event_title}</div>
                  )}
                </td>
                <td className="td text-right font-medium">{cents(m.outcome_prices[0])}</td>
                <td className={`td text-right ${tone(m.price_change_24h)}`}>
                  {m.price_change_24h ? signed(m.price_change_24h * 100, 1) : "—"}
                </td>
                <td className="td text-right">
                  {m.correlated_count > 0 ? <span className="font-semibold">{m.correlated_count}</span> : <span className="text-ink-3">0</span>}
                </td>
                <td className={`td text-right ${tone(m.max_correlation)}`}>{corrPct(m.max_correlation)}</td>
                <td className="td text-right" title={date(m.end_date)}>
                  {until(m.end_date, now)}
                </td>
                <td className="td text-right">{compact(m.volume_24h)}</td>
                <td className="td text-right">{compact(m.liquidity)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {!isLoading && !error && items.length === 0 && (
        <p className="p-6 font-sans text-ink-2">
          {q ? "No markets match this search. Try fewer words." : "No markets yet. The discovery bot adds them on its first sweep."}
        </p>
      )}

      <div className="num mt-auto flex items-center gap-3 border-t border-rule px-3 py-2 text-ink-2">
        <button className="btn" disabled={page === 0} onClick={() => setParam("page", String(page - 1))}>
          Previous
        </button>
        <span>
          Page {page + 1} of {pages}
        </span>
        <button className="btn" disabled={page + 1 >= pages} onClick={() => setParam("page", String(page + 1))}>
          Next
        </button>
        <span className="ml-auto font-sans text-ink-3">↑ ↓ to move, Enter to open</span>
      </div>
    </div>
  );
}
