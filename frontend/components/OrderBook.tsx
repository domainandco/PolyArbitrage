"use client";

import { cents, compact } from "@/lib/format";
import type { Book } from "@/lib/types";

const ROWS = 10;

export default function OrderBook({ book, onPick }: { book?: Book; onPick?: (price: number, side: "BUY" | "SELL") => void }) {
  if (!book) {
    return <div className="grid h-40 place-items-center font-sans text-ink-3">Loading the order book…</div>;
  }
  const bids = book.bids.slice(0, ROWS);
  const asks = book.asks.slice(0, ROWS);
  const maxSize = Math.max(1, ...bids.map((l) => l[1]), ...asks.map((l) => l[1]));
  const bestBid = bids[0]?.[0];
  const bestAsk = asks[0]?.[0];
  const spread = bestBid !== undefined && bestAsk !== undefined ? bestAsk - bestBid : null;
  const mid = spread !== null ? (bestAsk! + bestBid!) / 2 : null;

  const row = (lvl: [number, number] | undefined, side: "bid" | "ask", i: number) => {
    if (!lvl) return <div key={i} className="h-[22px]" />;
    const [p, s] = lvl;
    const pct = (s / maxSize) * 100;
    return (
      <button
        key={i}
        type="button"
        onClick={() => onPick?.(p, side === "ask" ? "BUY" : "SELL")}
        title={side === "ask" ? "Buy at this price" : "Sell at this price"}
        className={`relative flex h-[22px] w-full items-center px-2 hover:outline hover:outline-1 hover:outline-ink ${
          side === "bid" ? "flex-row-reverse" : ""
        }`}
      >
        <span
          className={`absolute inset-y-0 ${side === "bid" ? "right-0 bg-up/12" : "left-0 bg-down/12"}`}
          style={{ width: `${pct}%` }}
        />
        <span className={`relative font-medium ${side === "bid" ? "text-up" : "text-down"}`}>{cents(p)}</span>
        <span className={`relative text-ink-2 ${side === "bid" ? "mr-auto" : "ml-auto"}`}>{compact(s)}</span>
      </button>
    );
  };

  return (
    <div className="num text-[12px]">
      <div className="flex items-center justify-between border-b border-rule px-2 py-1 text-ink-2">
        <span>Bids</span>
        <span>
          mid <span className="text-ink">{cents(mid)}</span> · spread <span className="text-ink">{cents(spread)}</span>
        </span>
        <span>Asks</span>
      </div>
      <div className="grid grid-cols-2 divide-x divide-rule">
        <div>{Array.from({ length: ROWS }, (_, i) => row(bids[i], "bid", i))}</div>
        <div>{Array.from({ length: ROWS }, (_, i) => row(asks[i], "ask", i))}</div>
      </div>
    </div>
  );
}
