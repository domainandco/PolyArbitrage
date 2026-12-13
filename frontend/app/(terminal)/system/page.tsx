"use client";

import useSWR from "swr";
import { fetcher } from "@/lib/api";
import { ago, dateTime } from "@/lib/format";
import type { Stats } from "@/lib/types";

const ROLE: Record<string, string> = {
  discovery: "Finds new markets and backfills their price history",
  updater: "Refreshes prices of active markets, least recently updated first",
  archiver: "Archives markets past their end date, every 5 minutes",
  finder: "Correlates markets within each category",
};

function statLine(stats: Record<string, unknown>): string {
  return Object.entries(stats)
    .filter(([k, v]) => typeof v !== "object" && !k.endsWith("_ts"))
    .map(([k, v]) => `${k.replaceAll("_", " ")} ${typeof v === "number" ? v.toLocaleString() : String(v)}`)
    .join("   ");
}

export default function SystemPage() {
  const { data } = useSWR<Stats>("/stats", fetcher, { refreshInterval: 5_000 });
  if (!data) return <p className="p-4 font-sans text-ink-3">Loading…</p>;
  const active = data.markets.active ?? 0;
  const perCat = (data.bots.find((b) => b.name === "finder")?.stats.per_category ?? {}) as Record<string, number>;

  return (
    <div className="space-y-3 p-3">
      <dl className="num grid grid-cols-2 gap-px border border-ink bg-ink md:grid-cols-5">
        {[
          ["Active markets", active],
          ["Archived", data.markets.archived ?? 0],
          ["Price history loaded", `${data.history_backfilled.toLocaleString()} / ${active.toLocaleString()}`],
          ["Price points", data.price_points],
          ["Correlated pairs", data.pairs],
        ].map(([k, v]) => (
          <div key={k} className="bg-panel px-3 py-2">
            <dt className="font-sans text-ink-2">{k}</dt>
            <dd className="text-[18px] font-medium">{typeof v === "number" ? v.toLocaleString() : v}</dd>
          </div>
        ))}
      </dl>

      <section className="border border-ink bg-panel">
        <h2 className="panel-title border-b border-ink px-3 py-2">Bots</h2>
        <table className="w-full border-collapse">
          <thead>
            <tr>
              <th className="th">Bot</th>
              <th className="th">Last run</th>
              <th className="th">Last success</th>
              <th className="th">Counters</th>
            </tr>
          </thead>
          <tbody className="greenbar num">
            {data.bots.map((b) => (
              <tr key={b.name} className="align-top">
                <td className="td">
                  <div className="font-semibold">{b.name}</div>
                  <div className="font-sans text-[12px] text-ink-3">{ROLE[b.name]}</div>
                </td>
                <td className="td">
                  {dateTime(b.last_run_at)} <span className="text-ink-3">{ago(b.last_run_at)}</span>
                </td>
                <td className="td">{ago(b.last_ok_at)}</td>
                <td className="td whitespace-normal">
                  <div className="text-ink-2">{statLine(b.stats)}</div>
                  {b.last_error && <div className="text-down">{b.last_error}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {Object.keys(perCat).length > 0 && (
        <section className="border border-ink bg-panel">
          <h2 className="panel-title border-b border-ink px-3 py-2">Pairs by category, last finder run</h2>
          <ul className="num grid grid-cols-2 gap-x-6 px-3 py-2 md:grid-cols-4">
            {Object.entries(perCat).map(([k, v]) => (
              <li key={k} className="flex justify-between border-b border-rule-2 py-1">
                <span className="font-sans">{k}</span>
                <span>{v.toLocaleString()}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
