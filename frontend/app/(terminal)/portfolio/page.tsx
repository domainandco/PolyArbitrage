"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { api, fetcher } from "@/lib/api";
import { cents, dateTime, num, tone, usd } from "@/lib/format";
import type { ArbGroup, TerminalOrder } from "@/lib/types";

type Summary = { trading_enabled: boolean; wallet: string | null; balance: number | null; positions_value: number | null; error: string | null };
type Arb = { groups: ArbGroup[]; total_pnl: number; total_cost: number };
type OpenOrder = { id: string; asset_id: string; side: string; price: number; original_size: number; size_matched: number; outcome: string; status: string; created_at: string | null };
type Position = Record<string, string | number | boolean | null>;

function Section({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="border border-ink bg-panel">
      <div className="flex items-baseline gap-3 border-b border-ink px-3 py-2">
        <h2 className="panel-title">{title}</h2>
        <div className="num ml-auto text-ink-2">{aside}</div>
      </div>
      <div className="overflow-x-auto">{children}</div>
    </section>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="px-3 py-3 font-sans text-ink-3">{children}</p>;
}

export default function PortfolioPage() {
  const [posStatus, setPosStatus] = useState<"OPEN" | "CLOSED">("OPEN");
  const { data: s } = useSWR<Summary>("/portfolio/summary", fetcher, { refreshInterval: 30_000 });
  const { data: arb, mutate: refreshArb } = useSWR<Arb>("/arbitrage", fetcher, { refreshInterval: 30_000 });
  const enabled = s?.trading_enabled ?? false;
  const { data: open, error: openErr, mutate: refreshOpen } = useSWR<OpenOrder[]>(enabled ? "/orders/open" : null, fetcher, {
    refreshInterval: 15_000,
  });
  const { data: positions } = useSWR<Position[]>(s?.wallet ? `/portfolio/positions?status=${posStatus}` : null, fetcher, {
    refreshInterval: 60_000,
  });
  const { data: activity } = useSWR<Position[]>(s?.wallet ? "/portfolio/activity" : null, fetcher, { refreshInterval: 60_000 });
  const { data: log } = useSWR<TerminalOrder[]>("/orders/terminal", fetcher, { refreshInterval: 30_000 });
  const [busy, setBusy] = useState<string | null>(null);

  async function cancel(id: string) {
    setBusy(id);
    try {
      await api(`/orders/${id}`, { method: "DELETE" });
      await refreshOpen();
    } finally {
      setBusy(null);
    }
  }

  async function closeGroup(g: ArbGroup) {
    await api(`/arbitrage/${g.id}`, { method: "PATCH", json: { status: g.status === "open" ? "closed" : "open" } });
    await refreshArb();
  }

  const openGroups = arb?.groups.filter((g) => g.status === "open").length ?? 0;
  const unrealized = positions?.reduce((t, p) => t + Number(p.unrealized_pnl ?? 0), 0);

  return (
    <div className="space-y-3 p-3">
      {s && !s.wallet && (
        <p className="border border-amber-deep bg-amber/15 px-3 py-2 font-sans">
          No wallet is configured. Set POLYMARKET_WALLET_ADDRESS (and POLYMARKET_PRIVATE_KEY to trade) on the API service.
        </p>
      )}
      {s?.error && <p className="border border-down px-3 py-2 text-down">{s.error}</p>}

      <dl className="num grid grid-cols-2 gap-px border border-ink bg-ink md:grid-cols-5">
        {[
          ["Cash (pUSD)", usd(s?.balance), enabled ? "available to trade" : "trading off"],
          ["Positions value", usd(s?.positions_value), "at current prices"],
          ["Unrealized P&L", usd(unrealized), "open positions"],
          ["Arbitrage P&L", usd(arb?.total_pnl), `on ${usd(arb?.total_cost)} deployed`],
          ["Arbitrage pairs", String(arb?.groups.length ?? 0), `${openGroups} open`],
        ].map(([k, v, sub], i) => (
          <div key={k} className="bg-panel px-3 py-2">
            <dt className="font-sans text-ink-2">{k}</dt>
            <dd className={`text-[20px] font-medium ${i === 2 || i === 3 ? tone(i === 2 ? unrealized : arb?.total_pnl) : ""}`}>{v}</dd>
            <dd className="text-[12px] text-ink-3">{sub}</dd>
          </div>
        ))}
      </dl>
      {s?.wallet && <p className="num text-[12px] text-ink-3">Wallet {s.wallet}</p>}

      <Section title="Arbitrage pairs" aside={`total ${usd(arb?.total_pnl)}`}>
        {!arb?.groups.length ? (
          <Empty>Orders placed from a side-by-side market view are grouped here, with P&L per pair.</Empty>
        ) : (
          <table className="w-full border-collapse">
            <thead>
              <tr>
                <th className="th">Pair</th>
                <th className="th">Legs</th>
                <th className="th text-right">Cost</th>
                <th className="th text-right">Value</th>
                <th className="th text-right">P&L</th>
                <th className="th">Opened</th>
                <th className="th" />
              </tr>
            </thead>
            <tbody className="greenbar num">
              {arb.groups.map((g) => (
                <tr key={g.id} className="align-top">
                  <td className="td max-w-[28rem] whitespace-normal font-sans">
                    <div className="text-ink-3">#{g.id}</div>
                    <Link href={`/market/${g.market_a.id}?vs=${g.market_b.id}`} className="hover:underline">
                      {g.market_a.question}
                      <span className="text-ink-3"> vs </span>
                      {g.market_b.question}
                    </Link>
                  </td>
                  <td className="td">
                    {g.legs.map((l) => (
                      <div key={`${l.market_id}-${l.outcome}`}>
                        {num(l.shares)} {l.outcome} @ {l.shares ? cents(l.cost / l.shares) : "—"}¢{" "}
                        <span className="text-ink-3">now {cents(l.price)}¢</span>
                      </div>
                    ))}
                    {!g.legs.length && <span className="text-ink-3">no fills yet</span>}
                  </td>
                  <td className="td text-right">{usd(g.cost)}</td>
                  <td className="td text-right">{usd(g.value)}</td>
                  <td className={`td text-right font-semibold ${tone(g.pnl)}`}>{usd(g.pnl)}</td>
                  <td className="td">{dateTime(g.created_at)}</td>
                  <td className="td">
                    <button className="font-sans text-signal hover:underline" onClick={() => closeGroup(g)}>
                      {g.status === "open" ? "Mark closed" : "Reopen"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>

      <Section title="Open orders" aside={open ? `${open.length} resting` : undefined}>
        {!enabled ? (
          <Empty>Trading is off, so open orders can’t be listed.</Empty>
        ) : openErr ? (
          <p className="px-3 py-3 text-down">{openErr.message}</p>
        ) : !open?.length ? (
          <Empty>No resting orders.</Empty>
        ) : (
          <table className="w-full border-collapse">
            <thead>
              <tr>
                <th className="th">Placed</th>
                <th className="th">Side</th>
                <th className="th">Outcome</th>
                <th className="th text-right">Price ¢</th>
                <th className="th text-right">Size</th>
                <th className="th text-right">Filled</th>
                <th className="th">Status</th>
                <th className="th" />
              </tr>
            </thead>
            <tbody className="greenbar num">
              {open.map((o) => (
                <tr key={o.id}>
                  <td className="td">{dateTime(o.created_at)}</td>
                  <td className={`td font-semibold ${o.side === "BUY" ? "text-up" : "text-down"}`}>{o.side}</td>
                  <td className="td">{o.outcome}</td>
                  <td className="td text-right">{cents(o.price)}</td>
                  <td className="td text-right">{num(o.original_size)}</td>
                  <td className="td text-right">{num(o.size_matched)}</td>
                  <td className="td">{o.status}</td>
                  <td className="td">
                    <button className="font-sans text-down hover:underline" disabled={busy === o.id} onClick={() => cancel(o.id)}>
                      {busy === o.id ? "Canceling…" : "Cancel"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>

      <Section
        title="Positions"
        aside={
          <span className="seg font-sans" role="group" aria-label="Position status">
            <button aria-pressed={posStatus === "OPEN"} onClick={() => setPosStatus("OPEN")}>
              Open
            </button>
            <button aria-pressed={posStatus === "CLOSED"} onClick={() => setPosStatus("CLOSED")}>
              Closed
            </button>
          </span>
        }
      >
        {!positions?.length ? (
          <Empty>{s?.wallet ? "No positions." : "Configure a wallet to see positions."}</Empty>
        ) : (
          <table className="w-full border-collapse">
            <thead>
              <tr>
                <th className="th">Market</th>
                <th className="th">Outcome</th>
                <th className="th text-right">Shares</th>
                <th className="th text-right">Avg ¢</th>
                <th className="th text-right">Now ¢</th>
                <th className="th text-right">Value</th>
                <th className="th text-right">Unrealized</th>
                <th className="th text-right">Realized</th>
              </tr>
            </thead>
            <tbody className="greenbar num">
              {positions.map((p) => (
                <tr key={String(p.token_id)}>
                  <td className="td max-w-0 w-full">
                    <div className="truncate font-sans" title={String(p.title ?? "")}>
                      {String(p.title ?? p.slug ?? p.token_id)}
                    </div>
                  </td>
                  <td className="td">{String(p.outcome ?? "")}</td>
                  <td className="td text-right">{num(Number(p.current_size))}</td>
                  <td className="td text-right">{cents(Number(p.avg_price))}</td>
                  <td className="td text-right">{cents(Number(p.current_price))}</td>
                  <td className="td text-right">{usd(Number(p.current_value))}</td>
                  <td className={`td text-right ${tone(Number(p.unrealized_pnl))}`}>{usd(Number(p.unrealized_pnl))}</td>
                  <td className={`td text-right ${tone(Number(p.realized_pnl))}`}>{usd(Number(p.realized_pnl))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>

      <div className="grid gap-3 xl:grid-cols-2">
        <Section title="Transaction history">
          {!activity?.length ? (
            <Empty>{s?.wallet ? "No transactions yet." : "Configure a wallet to see transactions."}</Empty>
          ) : (
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="th">Time</th>
                  <th className="th">Type</th>
                  <th className="th">Market</th>
                  <th className="th text-right">Shares</th>
                  <th className="th text-right">¢</th>
                  <th className="th text-right">pUSD</th>
                </tr>
              </thead>
              <tbody className="greenbar num">
                {activity.map((a, i) => (
                  <tr key={`${a.transaction_hash}-${i}`}>
                    <td className="td">{dateTime(Number(a.timestamp))}</td>
                    <td className={`td ${a.side === "BUY" ? "text-up" : a.side === "SELL" ? "text-down" : ""}`}>
                      {String(a.side ?? a.type ?? "").toLowerCase()}
                    </td>
                    <td className="td max-w-0 w-full">
                      <div className="truncate font-sans" title={String(a.title ?? "")}>
                        {String(a.title ?? "—")} {a.outcome ? <span className="text-ink-3">{String(a.outcome)}</span> : null}
                      </div>
                    </td>
                    <td className="td text-right">{a.size !== undefined ? num(Number(a.size)) : "—"}</td>
                    <td className="td text-right">{a.price ? cents(Number(a.price)) : "—"}</td>
                    <td className="td text-right">{a.usdc_size !== undefined ? num(Number(a.usdc_size)) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Section>

        <Section title="Terminal order log">
          {!log?.length ? (
            <Empty>Orders you place from this terminal are logged here.</Empty>
          ) : (
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="th">Time</th>
                  <th className="th">Order</th>
                  <th className="th">Market</th>
                  <th className="th text-right">Filled</th>
                  <th className="th">Status</th>
                </tr>
              </thead>
              <tbody className="greenbar num">
                {log.map((o) => (
                  <tr key={o.id}>
                    <td className="td">{dateTime(o.created_at)}</td>
                    <td className={`td ${o.side === "BUY" ? "text-up" : "text-down"}`}>
                      {o.side.toLowerCase()} {o.order_type.toLowerCase()} {o.outcome}
                      {o.price ? ` @ ${cents(o.price)}` : ""}
                    </td>
                    <td className="td max-w-0 w-full">
                      <Link href={`/market/${o.market_id}`} className="block truncate font-sans hover:underline" title={o.question ?? ""}>
                        {o.question}
                      </Link>
                    </td>
                    <td className="td text-right">{num(o.filled_size)}</td>
                    <td className={`td ${o.status === "rejected" || o.status === "error" ? "text-down" : ""}`} title={o.error ?? ""}>
                      {o.status}
                      {o.arb_group_id ? <span className="text-ink-3"> #{o.arb_group_id}</span> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Section>
      </div>
    </div>
  );
}
