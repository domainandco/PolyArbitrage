"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { fetcher } from "@/lib/api";
import { cents, compact, date, signed, tone, until } from "@/lib/format";
import type { Book, MarketDetail } from "@/lib/types";
import OrderBook from "./OrderBook";
import OrderTicket, { type TicketPreset } from "./OrderTicket";

export default function MarketPanel({
  market,
  pairMarketId,
  accent,
  tradingEnabled,
  onClose,
}: {
  market: MarketDetail;
  pairMarketId?: string | null;
  accent: string;
  tradingEnabled: boolean;
  onClose?: () => void;
}) {
  const [outcome, setOutcome] = useState(0);
  const [preset, setPreset] = useState<TicketPreset>(null);
  const { data: books, error } = useSWR<Book[]>(market.status === "active" ? `/markets/${market.id}/book` : null, fetcher, {
    refreshInterval: 5_000,
  });

  return (
    <section className="flex min-w-0 flex-col border border-ink bg-panel" style={{ borderTop: `3px solid ${accent}` }}>
      <div className="flex items-start gap-2 border-b border-rule px-3 py-2">
        <div className="min-w-0 flex-1">
          <h2 className="panel-title leading-snug">
            <Link href={`/market/${market.id}`} className="hover:underline">
              {market.question}
            </Link>
          </h2>
          {market.event_title && market.event_title !== market.question && (
            <p className="truncate font-sans text-[12px] text-ink-3">{market.event_title}</p>
          )}
        </div>
        {onClose && (
          <button className="text-ink-2 hover:text-ink" onClick={onClose} aria-label="Remove comparison">
            ✕
          </button>
        )}
      </div>

      <dl className="num grid grid-cols-4 gap-px border-b border-rule bg-rule-2 text-[12px]">
        {[
          ["Ends", until(market.end_date), date(market.end_date)],
          ["Vol 24h", compact(market.volume_24h), `total ${compact(market.volume)}`],
          ["Liquidity", compact(market.liquidity), market.neg_risk ? "neg-risk" : ""],
          ["24h", market.price_change_24h ? signed(market.price_change_24h * 100, 1) : "—", "cents"],
        ].map(([k, v, sub]) => (
          <div key={k} className="bg-panel px-2 py-1.5">
            <dt className="font-sans text-ink-3">{k}</dt>
            <dd className={`text-[14px] font-medium ${k === "24h" ? tone(market.price_change_24h) : ""}`}>{v}</dd>
            <dd className="text-ink-3">{sub}</dd>
          </div>
        ))}
      </dl>

      {market.status !== "active" && (
        <p className="border-b border-rule bg-band px-3 py-1.5 font-sans">
          {market.status === "archived" ? "Archived" : "Ended"}
          {market.resolved_outcome ? `, resolved ${market.resolved_outcome}` : ""}.
        </p>
      )}

      <div className="flex border-b border-rule" role="tablist" aria-label="Outcome">
        {market.outcomes.map((o, i) => (
          <button
            key={o}
            role="tab"
            aria-selected={outcome === i}
            onClick={() => setOutcome(i)}
            className={`num flex flex-1 items-baseline justify-between gap-2 px-3 py-1.5 ${
              outcome === i ? "bg-ink text-panel" : "hover:bg-band"
            }`}
          >
            <span className="truncate font-sans">{o}</span>
            <span className="text-[15px] font-semibold">{cents(market.outcome_prices[i])}¢</span>
          </button>
        ))}
      </div>

      {market.status === "active" &&
        (error ? (
          <p className="px-3 py-3 text-down">Order book unavailable: {error.message}</p>
        ) : (
          <OrderBook book={books?.[outcome]} onPick={(price, side) => setPreset({ price, side, nonce: Date.now() })} />
        ))}

      <div className="border-t border-rule">
        <OrderTicket
          market={market}
          outcomeIndex={outcome}
          pairMarketId={pairMarketId}
          preset={preset}
          tradingEnabled={tradingEnabled}
        />
      </div>

      <div className="mt-auto flex justify-between border-t border-rule px-3 py-1.5 text-[12px] text-ink-3">
        <span className="num">id {market.id}</span>
        <a href={market.polymarket_url} target="_blank" rel="noreferrer" className="underline-offset-2 hover:text-ink hover:underline">
          Open on Polymarket
        </a>
      </div>
    </section>
  );
}
