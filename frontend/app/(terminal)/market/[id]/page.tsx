"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import useSWR from "swr";
import MarketPanel from "@/components/MarketPanel";
import PriceChart, { type Series } from "@/components/PriceChart";
import { fetcher } from "@/lib/api";
import { cents, corr, corrPct, date, signed, tone, until } from "@/lib/format";
import type { CorrelationRow, MarketDetail } from "@/lib/types";

const INK = "#17212b";
const BLUE = "#1d4ed8";
const RANGES = [
  { id: 7, label: "7d" },
  { id: 30, label: "30d" },
  { id: 3650, label: "All" },
];

export default function MarketPage() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const vs = params.get("vs");
  const [days, setDays] = useState(30);

  const { data: me } = useSWR<{ trading_enabled: boolean }>("/auth/me", fetcher);
  const { data: a, error } = useSWR<MarketDetail>(`/markets/${id}`, fetcher, { refreshInterval: 20_000 });
  const { data: b } = useSWR<MarketDetail>(vs ? `/markets/${vs}` : null, fetcher, { refreshInterval: 20_000 });
  const { data: corrs } = useSWR<CorrelationRow[]>(`/markets/${id}/correlations`, fetcher, { refreshInterval: 60_000 });
  const pair = corrs?.find((c) => c.market.id === vs);
  // When comparing, chart from the aligned start so both lines cover the same window.
  const histDays = pair?.aligned_start
    ? Math.max(days, Math.ceil((Date.now() - new Date(pair.aligned_start).getTime()) / 86_400_000) + 1)
    : days;
  const { data: ha } = useSWR<[number, number][]>(`/markets/${id}/history?days=${histDays}`, fetcher, { refreshInterval: 60_000 });
  const { data: hb } = useSWR<[number, number][]>(vs ? `/markets/${vs}/history?days=${histDays}` : null, fetcher, {
    refreshInterval: 60_000,
  });

  const series = useMemo(() => {
    const out: Series[] = [];
    if (a && ha) out.push({ label: a.question, color: INK, points: ha });
    if (b && hb) out.push({ label: b.question, color: BLUE, points: hb });
    return out;
  }, [a, b, ha, hb]);

  function compare(otherId: string | null) {
    router.push(otherId ? `/market/${id}?vs=${otherId}` : `/market/${id}`, { scroll: false });
  }

  if (error) return <p className="p-4 text-down">{error.message}</p>;
  if (!a) return <p className="p-4 font-sans text-ink-3">Loading market…</p>;
  const strong = corrs?.filter((c) => c.price_corr !== null) ?? [];
  const trading = me?.trading_enabled ?? false;

  return (
    <div className="space-y-3 p-3">
      <section className="border border-ink bg-panel">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-rule px-3 py-2">
          <h1 className="panel-title text-[16px]">{vs && b ? "Side by side" : "Price history"}</h1>
          {series.map((s) => (
            <span key={s.label} className="flex min-w-0 max-w-[40%] items-center gap-1.5 font-sans text-ink-2">
              <span className="inline-block h-0.5 w-4 shrink-0" style={{ background: s.color }} />
              <span className="truncate">{s.label}</span>
            </span>
          ))}
          <div className="seg num ml-auto" role="group" aria-label="Range">
            {RANGES.map((r) => (
              <button key={r.id} aria-pressed={days === r.id} onClick={() => setDays(r.id)}>
                {r.label}
              </button>
            ))}
          </div>
        </div>
        {pair && (
          <div className="num flex flex-wrap gap-x-6 gap-y-1 border-b border-rule bg-band px-3 py-1.5">
            <span>
              price corr <b className={tone(pair.price_corr)}>{corrPct(pair.price_corr)}</b>
            </span>
            <span>
              change corr <b className={tone(pair.return_corr)}>{corr(pair.return_corr)}</b>
            </span>
            <span>
              text match <b>{Math.round(pair.semantic_score * 100)}%</b>
            </span>
            <span>
              gap <b>{pair.price_gap !== null ? signed(pair.price_gap * 100, 1) : "—"}¢</b>
            </span>
            <span className="text-ink-2">
              {pair.n_points} samples at {pair.bucket_seconds / 3600}h from {date(pair.aligned_start)}
              {pair.same_event ? " · same event" : ""}
            </span>
          </div>
        )}
        <div className="px-1 py-2">
          <PriceChart series={series} marker={pair?.aligned_start ? new Date(pair.aligned_start).getTime() / 1000 : null} />
        </div>
      </section>

      <div className={`grid gap-3 ${vs ? "xl:grid-cols-2" : "xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"}`}>
        <MarketPanel market={a} pairMarketId={vs} accent={INK} tradingEnabled={trading} />
        {vs && b ? (
          <MarketPanel market={b} pairMarketId={a.id} accent={BLUE} tradingEnabled={trading} onClose={() => compare(null)} />
        ) : (
          <section className="border border-dashed border-ink-3 bg-panel/60 p-4">
            <h2 className="panel-title mb-1">Compare with a correlated market</h2>
            <p className="mb-3 font-sans text-ink-2">
              Pick a market to open it alongside this one. Orders placed from the side-by-side view are tracked together as an
              arbitrage pair.
            </p>
            <ul className="num divide-y divide-rule-2">
              {(strong.length ? strong : corrs ?? []).slice(0, 6).map((c) => (
                <li key={c.market.id}>
                  <button onClick={() => compare(c.market.id)} className="flex w-full items-center gap-3 py-1.5 text-left hover:bg-band">
                    <span className={`w-12 shrink-0 text-right font-semibold ${tone(c.price_corr)}`}>{corrPct(c.price_corr)}</span>
                    <span className="truncate font-sans">{c.market.question}</span>
                  </button>
                </li>
              ))}
              {corrs && corrs.length === 0 && (
                <li className="py-2 font-sans text-ink-3">
                  No related markets found yet. The finder recalculates every 30 minutes.
                </li>
              )}
            </ul>
          </section>
        )}
      </div>

      <section className="border border-ink bg-panel">
        <div className="flex items-baseline gap-3 border-b border-ink px-3 py-2">
          <h2 className="panel-title">Correlated markets</h2>
          <span className="num text-ink-2">
            {strong.length} with price data · {corrs?.length ?? 0} related by text
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <thead>
              <tr>
                <th className="th">Market</th>
                <th className="th text-right" title="Pearson correlation of prices from the aligned start date">
                  Correlation
                </th>
                <th className="th text-right" title="Correlation of hour-to-hour price changes">
                  Change corr
                </th>
                <th className="th text-right" title="Similarity of the market questions">
                  Text match
                </th>
                <th className="th text-right">Yes ¢</th>
                <th className="th text-right" title="This market's Yes price minus the other's">
                  Gap ¢
                </th>
                <th className="th text-right">Samples</th>
                <th className="th text-right">Deadline</th>
                <th className="th" />
              </tr>
            </thead>
            <tbody className="greenbar num">
              {corrs?.map((c) => (
                <tr key={c.market.id} aria-selected={c.market.id === vs}>
                  <td className="td max-w-0 w-full">
                    <div className="truncate font-sans text-[14px]" title={c.market.question}>
                      {c.market.question}
                      {c.same_event && <span className="ml-2 text-[11px] text-ink-3">same event</span>}
                    </div>
                  </td>
                  <td className={`td text-right font-semibold ${tone(c.price_corr)}`}>{corrPct(c.price_corr)}</td>
                  <td className={`td text-right ${tone(c.return_corr)}`}>{corr(c.return_corr)}</td>
                  <td className="td text-right">{Math.round(c.semantic_score * 100)}%</td>
                  <td className="td text-right">{cents(c.market.outcome_prices[0])}</td>
                  <td className="td text-right">{c.price_gap !== null ? signed(c.price_gap * 100, 1) : "—"}</td>
                  <td className="td text-right">{c.n_points || "—"}</td>
                  <td className="td text-right" title={date(c.market.end_date)}>
                    {until(c.market.end_date)}
                  </td>
                  <td className="td">
                    <div className="flex gap-3 font-sans">
                      <button className="text-signal hover:underline" onClick={() => compare(c.market.id)}>
                        Compare
                      </button>
                      <button className="text-ink-2 hover:underline" onClick={() => router.push(`/market/${c.market.id}`)}>
                        Open
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {a.description && (
          <details className="border-t border-rule px-3 py-2 font-sans">
            <summary className="cursor-pointer text-ink-2">Resolution rules</summary>
            <p className="mt-2 max-w-[78ch] whitespace-pre-line leading-relaxed">{a.description}</p>
          </details>
        )}
      </section>
    </div>
  );
}
