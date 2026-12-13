export type Market = {
  id: string;
  question: string;
  slug: string;
  event_id: string | null;
  event_title: string | null;
  category: string;
  image: string | null;
  outcomes: string[];
  outcome_prices: (number | null)[];
  best_bid: number | null;
  best_ask: number | null;
  last_trade_price: number | null;
  price_change_24h: number | null;
  volume: number;
  volume_24h: number;
  liquidity: number;
  start_date: string | null;
  end_date: string | null;
  status: string;
  resolved_outcome: string | null;
  correlated_count: number;
  max_correlation: number | null;
  last_updated_at: string | null;
};

export type MarketDetail = Market & {
  description: string | null;
  condition_id: string | null;
  asset_ids: string[];
  neg_risk: boolean;
  tick_size: number | null;
  min_order_size: number | null;
  discovered_at: string;
  update_count: number;
  polymarket_url: string;
};

export type Category = { slug: string; name: string; count: number };

export type CorrelationRow = {
  market: Market;
  price_corr: number | null;
  return_corr: number | null;
  semantic_score: number;
  n_points: number;
  bucket_seconds: number;
  aligned_start: string | null;
  window_end: string | null;
  same_event: boolean;
  price_gap: number | null;
  computed_at: string;
};

export type Level = [number, number];
export type Book = {
  outcome: string;
  outcome_index: number;
  asset_id: string;
  bids: Level[];
  asks: Level[];
  tick_size: number | null;
  min_order_size: number | null;
  last_trade_price: number | null;
};

export type BotRow = {
  name: string;
  last_run_at: string | null;
  last_ok_at: string | null;
  last_error: string | null;
  stats: Record<string, unknown>;
};

export type Stats = {
  markets: Record<string, number>;
  pairs: number;
  markets_with_correlations: number;
  history_backfilled: number;
  price_points: number;
  bots: BotRow[];
  now: string;
};

export type TerminalOrder = {
  id: number;
  arb_group_id: number | null;
  market_id: string;
  question: string | null;
  outcome: string;
  side: "BUY" | "SELL";
  order_type: "MARKET" | "LIMIT";
  price: number | null;
  size: number | null;
  amount: number | null;
  pm_order_id: string | null;
  status: string;
  error: string | null;
  filled_size: number;
  filled_cost: number;
  created_at: string;
};

export type ArbLeg = {
  market_id: string;
  outcome: string;
  shares: number;
  cost: number;
  price: number | null;
  value: number | null;
  pnl: number | null;
};

export type ArbGroup = {
  id: number;
  status: string;
  created_at: string;
  market_a: { id: string; question: string | null; status: string | null };
  market_b: { id: string; question: string | null; status: string | null };
  legs: ArbLeg[];
  orders: TerminalOrder[];
  cost: number;
  value: number;
  pnl: number;
};

export type OpportunityLeg = {
  market_id: string;
  question: string;
  label: string;
  outcome: "Yes" | "No";
  asset_id: string;
  best_ask: number;
  avg_price: number | null;
  max_price: number | null;
  shares: number;
  spend: number;
  fees: number;
  fee_rate: number | null;
};

export type Opportunity = {
  id: number;
  kind: "ladder" | "all_no" | "all_yes";
  event_id: string | null;
  title: string;
  category: string | null;
  basis: string;
  legs: OpportunityLeg[];
  payout: number;
  best_cost: number;
  edge: number;
  size: number;
  cost: number;
  fees: number;
  profit: number;
  peak_profit: number;
  roi: number | null;
  annualized: number | null;
  min_order_ok: boolean;
  end_date: string | null;
  status: "live" | "gone";
  first_seen_at: string;
  last_seen_at: string;
};

export type Opportunities = {
  items: Opportunity[];
  counts: { live: number; gone: number };
  scanned_at: string | null;
  scanner: Record<string, unknown> | null;
};
