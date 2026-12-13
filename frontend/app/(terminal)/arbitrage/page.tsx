"use client";

import Link from "next/link";
import { Fragment, useState } from "react";
import useSWR from "swr";
import { fetcher } from "@/lib/api";
import { ago, cents, num, until, usd } from "@/lib/format";
import type { Opportunities, Opportunity } from "@/lib/types";

const KINDS = [
  { id: "", label: "All" },
  { id: "ladder", label: "Ladders" },
  { id: "all_no", label: "All No" },
  { id: "all_yes", label: "All Yes" },
] as const;

const KIND_LABEL: Record<Opportunity["kind"], string> = { ladder: "Ladder", all_no: "All No", all_yes: "All Yes" };

function pct(n: number | null | undefined, digits = 1): string {
  if (n === null || n === undefined) return "—";
  return `${(n * 100).toFixed(digits)}%`;
}

function span(from: string, to: string): string {
  const s = Math.max(0, Math.floor((new Date(to).getTime() - new Date(from).getTime()) / 1000));
  if (s < 90) return `${s}s`;
  if (s < 5400) return `${Math.round(s / 60)}m`;
  if (s < 172800) return `${Math.round(s / 3600)}h`;
  return `${Math.round(s / 86400)}d`;
}

function legSummary(o: Opportunity): string {
  if (o.kind === "ladder") return o.legs.map((l) => `${l.outcome} ${l.label}`).join(" + ");
  return `${o.legs[0]?.outcome ?? ""} on ${o.legs.length} outcomes`;
}

function Detail({ o }: { o: Opportunity }) {
  const pair = o.legs.length === 2 ? `/market/${o.legs[0].market_id}?vs=${o.legs[1].market_id}` : null;
  return (
    <div className="space-y-2 px-3 py-3">
      <p className="max-w-[80ch] font-sans text-ink-2">{o.basis}</p>
      <p className="num text-ink-2">
        One set costs {cents(o.best_cost)}¢ at the best asks (fees included) and pays at least {usd(o.payout)}. Buying{" "}
        {num(o.size, 1)} sets uses the price levels below; each extra set would cost more than it pays.
      </p>
      {!o.min_order_ok && (
        <p className="border border-amber-deep bg-amber/15 px-2 py-1 font-sans">
          The fillable size is below the minimum order size of at least one leg, so this can&apos;t be traded as shown.
        </p>
      )}
      <table className="w-full border-collapse border border-rule bg-panel">
        <thead>
          <tr>
            <th className="th">Buy</th>
            <th className="th">Market</th>
            <th className="th text-right">Best ask</th>
            <th className="th text-right">Limit price</th>
            <th className="th text-right">Shares</th>
            <th className="th text-right">Avg price</th>
            <th className="th text-right">Fees</th>
            <th className="th text-right">Spend</th>
          </tr>
        </thead>
        <tbody className="num">
          {o.legs.map((l) => (
            <tr key={l.asset_id} className="border-t border-rule-2">
              <td className={`td font-semibold ${l.outcome === "Yes" ? "text-up" : "text-down"}`}>{l.outcome}</td>
              <td className="td max-w-[36rem] whitespace-normal font-sans">
                <Link href={`/market/${l.market_id}`} className="hover:underline">
                  {l.question}
                </Link>
              </td>
              <td className="td text-right">{cents(l.best_ask)}¢</td>
              <td className="td text-right">{cents(l.max_price)}¢</td>
              <td className="td text-right">{num(l.shares, 1)}</td>
              <td className="td text-right">{cents(l.avg_price, 2)}¢</td>
              <td className="td text-right">{usd(l.fees)}</td>
              <td className="td text-right">{usd(l.spend)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="flex items-center gap-4 font-sans">
        {pair && (
          <Link href={pair} className="btn inline-flex items-center">
            Open side by side
          </Link>
        )}
        <span className="text-ink-3">
          Prices move: check both books again before trading, and place every leg as a limit order at its limit price.
        </span>
      </div>
    </div>
  );
}

export default function ArbitragePage() {
  const [status, setStatus] = useState<"live" | "gone">("live");
  const [kind, setKind] = useState<string>("");
  const [open, setOpen] = useState<number | null>(null);
  const qs = new URLSearchParams({ status });
  if (kind) qs.set("kind", kind);
  const { data, error, isLoading } = useSWR<Opportunities>(`/opportunities?${qs}`, fetcher, {
    refreshInterval: status === "live" ? 15_000 : 60_000,
    keepPreviousData: true,
  });
  const items = data?.items ?? [];
  const checked = Number(data?.scanner?.candidates ?? 0);

  return (
    <div className="flex min-h-full flex-col">
      <div className="flex flex-wrap items-center gap-3 border-b border-ink bg-panel px-3 py-2">
        <h1 className="panel-title text-[16px]">Arbitrage</h1>
        <div className="seg" role="group" aria-label="Status">
          <button aria-pressed={status === "live"} onClick={() => setStatus("live")}>
            Live <span className="num">{data?.counts.live ?? 0}</span>
          </button>
          <button aria-pressed={status === "gone"} onClick={() => setStatus("gone")}>
            Recently gone <span className="num">{data?.counts.gone ?? 0}</span>
          </button>
        </div>
        <div className="seg" role="group" aria-label="Kind">
          {KINDS.map((k) => (
            <button key={k.id} aria-pressed={kind === k.id} onClick={() => setKind(k.id)}>
              {k.label}
            </button>
          ))}
        </div>
        <span className="num ml-auto text-ink-2">
          scanned {ago(data?.scanned_at)} · {checked.toLocaleString()} near-misses checked against live books
        </span>
      </div>
      <p className="max-w-[100ch] border-b border-rule px-3 py-2 font-sans text-ink-2">
        Each row is a set of shares that pays more in its worst case than it costs at the current asks, taker fees included.
        Ladders pair Yes on a broader threshold with No on a narrower one; All No and All Yes cover the outcomes of one
        neg-risk event.
      </p>

      {error && <p className="px-3 py-3 text-down">{error.message}</p>}
      {!error && !isLoading && !items.length && (
        <p className="px-3 py-3 font-sans text-ink-3">
          {status === "live"
            ? "Nothing right now. The scanner checks every minute; mismatches usually last minutes, so leave this open."
            : "No opportunities have closed in the last 7 days."}
        </p>
      )}

      {!!items.length && (
        <table className="w-full border-collapse">
          <thead className="sticky top-0 bg-panel">
            <tr>
              <th className="th">Kind</th>
              <th className="th">Event and legs</th>
              <th className="th text-right">Edge / set</th>
              <th className="th text-right">Sets</th>
              <th className="th text-right">Cost</th>
              <th className="th text-right">Profit</th>
              <th className="th text-right">Return</th>
              <th className="th text-right">Annualized</th>
              <th className="th">Ends</th>
              <th className="th">{status === "live" ? "Live for" : "Lasted"}</th>
            </tr>
          </thead>
          <tbody className="greenbar num">
            {items.map((o) => (
              <Fragment key={o.id}>
                <tr
                  aria-selected={open === o.id}
                  aria-expanded={open === o.id}
                  tabIndex={0}
                  onClick={() => setOpen(open === o.id ? null : o.id)}
                  onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setOpen(open === o.id ? null : o.id))}
                  className="cursor-pointer align-top"
                >
                  <td className="td font-sans">{KIND_LABEL[o.kind]}</td>
                  <td className="td max-w-[40rem] whitespace-normal">
                    <div className="font-sans font-medium">{o.title}</div>
                    <div className="text-[12px] text-ink-2">{legSummary(o)}</div>
                  </td>
                  <td className="td text-right font-semibold text-up">{cents(o.edge, 2)}¢</td>
                  <td className={`td text-right ${o.min_order_ok ? "" : "text-amber-deep"}`}>{num(o.size, 1)}</td>
                  <td className="td text-right">{usd(o.cost)}</td>
                  <td className="td text-right font-semibold text-up">{usd(o.profit)}</td>
                  <td className="td text-right">{pct(o.roi, 2)}</td>
                  <td className="td text-right">{pct(o.annualized, 0)}</td>
                  <td className="td">{until(o.end_date)}</td>
                  <td className="td">
                    {status === "live" ? span(o.first_seen_at, new Date().toISOString()) : `${span(o.first_seen_at, o.last_seen_at)}, gone ${ago(o.last_seen_at)}`}
                  </td>
                </tr>
                {open === o.id && (
                  <tr className="bg-paper">
                    <td colSpan={10} className="border-y border-ink p-0">
                      <Detail o={o} />
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
