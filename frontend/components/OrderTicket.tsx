"use client";

import { useEffect, useState } from "react";
import { useSWRConfig } from "swr";
import { api } from "@/lib/api";
import { num, usd } from "@/lib/format";
import type { MarketDetail } from "@/lib/types";

type Side = "BUY" | "SELL";
type Kind = "MARKET" | "LIMIT";
export type TicketPreset = { price: number; side: Side; nonce: number } | null;

type Result = { ok: boolean; status: string; error: string | null; filled_size: number; arb_group_id: number | null };

export default function OrderTicket({
  market,
  outcomeIndex,
  pairMarketId,
  preset,
  tradingEnabled,
}: {
  market: MarketDetail;
  outcomeIndex: number;
  pairMarketId?: string | null;
  preset: TicketPreset;
  tradingEnabled: boolean;
}) {
  const { mutate } = useSWRConfig();
  const [side, setSide] = useState<Side>("BUY");
  const [kind, setKind] = useState<Kind>("LIMIT");
  const [price, setPrice] = useState("");
  const [shares, setShares] = useState("");
  const [amount, setAmount] = useState("");
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!preset) return;
    setKind("LIMIT");
    setSide(preset.side);
    setPrice((preset.price * 100).toFixed(1).replace(/\.0$/, ""));
    setReview(false);
  }, [preset]);

  useEffect(() => {
    setReview(false);
    setResult(null);
    setError(null);
  }, [outcomeIndex, side, kind]);

  const outcome = market.outcomes[outcomeIndex] ?? "";
  const p = Number(price) / 100;
  const n = Number(shares);
  const amt = Number(amount);
  const tick = market.tick_size ?? 0.01;
  const minSize = market.min_order_size ?? 5;

  let problem: string | null = null;
  if (kind === "LIMIT") {
    if (!(p > 0 && p < 1)) problem = "Enter a price between 0 and 100¢.";
    else if (Math.abs(Math.round(p / tick) * tick - p) > 1e-9) problem = `Price must be a multiple of ${(tick * 100).toFixed(1)}¢.`;
    else if (!(n >= minSize)) problem = `Minimum order is ${minSize} shares.`;
  } else if (side === "BUY") {
    if (!(amt > 0)) problem = "Enter how much pUSD to spend.";
    if (price && !(p > 0 && p < 1)) problem = "The price cap must be between 0 and 100¢.";
  } else {
    if (!(n > 0)) problem = "Enter how many shares to sell.";
    if (price && !(p > 0 && p < 1)) problem = "The price floor must be between 0 and 100¢.";
  }

  const cost = kind === "LIMIT" ? p * n : side === "BUY" ? amt : null;
  const label = `${side === "BUY" ? "Buy" : "Sell"} ${outcome}`;

  async function place() {
    setBusy(true);
    setError(null);
    try {
      const r = await api<Result>("/orders", {
        method: "POST",
        json: {
          market_id: market.id,
          outcome_index: outcomeIndex,
          side,
          order_type: kind,
          price: price ? p : null,
          size: kind === "LIMIT" || side === "SELL" ? n : null,
          amount: kind === "MARKET" && side === "BUY" ? amt : null,
          pair_market_id: pairMarketId ?? null,
        },
      });
      setResult(r);
      setReview(false);
      mutate((k) => typeof k === "string" && (k.startsWith("/arbitrage") || k.startsWith("/orders") || k.includes("/book")));
    } catch (e) {
      setError(e instanceof Error ? e.message : "The order failed.");
    } finally {
      setBusy(false);
    }
  }

  if (!tradingEnabled) {
    return (
      <p className="px-3 py-3 font-sans text-ink-2">
        Trading is off. Set POLYMARKET_PRIVATE_KEY and POLYMARKET_WALLET_ADDRESS on the API service to place orders.
      </p>
    );
  }
  if (market.status !== "active") {
    return <p className="px-3 py-3 font-sans text-ink-2">This market is {market.status}; it no longer takes orders.</p>;
  }

  return (
    <div className="space-y-2 px-3 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="seg font-sans" role="group" aria-label="Side">
          <button aria-pressed={side === "BUY"} onClick={() => setSide("BUY")}>
            Buy
          </button>
          <button aria-pressed={side === "SELL"} onClick={() => setSide("SELL")}>
            Sell
          </button>
        </div>
        <div className="seg font-sans" role="group" aria-label="Order type">
          <button aria-pressed={kind === "LIMIT"} onClick={() => setKind("LIMIT")}>
            Limit
          </button>
          <button aria-pressed={kind === "MARKET"} onClick={() => setKind("MARKET")}>
            Market
          </button>
        </div>
        <span className="font-sans font-semibold">{outcome}</span>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <label className="block">
          <span className="mb-0.5 block font-sans text-[12px] text-ink-2">
            {kind === "LIMIT" ? "Limit price (¢)" : side === "BUY" ? "Price cap (¢, optional)" : "Price floor (¢, optional)"}
          </span>
          <input className="field num w-full" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
        </label>
        {kind === "MARKET" && side === "BUY" ? (
          <label className="block">
            <span className="mb-0.5 block font-sans text-[12px] text-ink-2">Spend (pUSD)</span>
            <input className="field num w-full" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </label>
        ) : (
          <label className="block">
            <span className="mb-0.5 block font-sans text-[12px] text-ink-2">Shares</span>
            <input className="field num w-full" inputMode="decimal" value={shares} onChange={(e) => setShares(e.target.value)} />
          </label>
        )}
      </div>

      <div className="num flex justify-between text-[12px] text-ink-2">
        <span>{cost !== null && Number.isFinite(cost) ? `${side === "BUY" ? "Cost" : "Proceeds"} ${usd(cost)}` : ""}</span>
        <span>{kind === "LIMIT" && side === "BUY" && n > 0 ? `Pays ${usd(n)} if ${outcome}` : ""}</span>
      </div>

      {!review ? (
        <button className="btn w-full" disabled={!!problem} onClick={() => setReview(true)} title={problem ?? undefined}>
          Review order
        </button>
      ) : (
        <div className="border border-ink bg-white p-2">
          <p className="num mb-2">
            {label} · {kind === "LIMIT" ? `${num(n, 2)} sh @ ${price}¢` : side === "BUY" ? `${usd(amt)}${price ? ` cap ${price}¢` : ""}` : `${num(n, 2)} sh${price ? ` floor ${price}¢` : ""}`}
            {pairMarketId ? " · arbitrage pair" : ""}
          </p>
          <div className="flex gap-2">
            <button
              className={`btn flex-1 text-white ${side === "BUY" ? "border-up bg-up! hover:opacity-90" : "border-down bg-down! hover:opacity-90"}`}
              disabled={busy}
              onClick={place}
            >
              {busy ? "Placing…" : `Place ${label.toLowerCase()}`}
            </button>
            <button className="btn" disabled={busy} onClick={() => setReview(false)}>
              Edit
            </button>
          </div>
        </div>
      )}
      {problem && (price || shares || amount) && !review && <p className="text-[12px] text-ink-2">{problem}</p>}
      {error && (
        <p role="alert" className="text-down">
          {error}
        </p>
      )}
      {result && (
        <p role="status" className={result.ok ? "text-up" : "text-down"}>
          {result.ok
            ? `Order ${result.status}${result.filled_size ? `, ${num(result.filled_size)} shares filled` : ""}${result.arb_group_id ? ` · pair #${result.arb_group_id}` : ""}.`
            : `Rejected: ${result.error}`}
        </p>
      )}
    </div>
  );
}
