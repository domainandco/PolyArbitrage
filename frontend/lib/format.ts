/** Price as cents with one decimal: 0.4625 -> "46.3". */
export function cents(p: number | null | undefined, digits = 1): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "—";
  return (p * 100).toFixed(digits);
}

/** Signed correlation: 0.873 -> "+0.87". */
export function corr(c: number | null | undefined): string {
  if (c === null || c === undefined) return "—";
  return `${c >= 0 ? "+" : "−"}${Math.abs(c).toFixed(2)}`;
}

/** Correlation as a percent: 0.873 -> "+87%". */
export function corrPct(c: number | null | undefined): string {
  if (c === null || c === undefined) return "—";
  return `${c >= 0 ? "+" : "−"}${Math.round(Math.abs(c) * 100)}%`;
}

export function signed(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined) return "—";
  return `${n >= 0 ? "+" : "−"}${Math.abs(n).toFixed(digits)}`;
}

export function usd(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined) return "—";
  const sign = n < 0 ? "−" : "";
  return `${sign}$${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

export function compact(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  const a = Math.abs(n);
  if (a >= 1e9) return `${(n / 1e9).toFixed(1)}B`;
  if (a >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (a >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
  return n.toFixed(0);
}

export function num(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined) return "—";
  return n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** Time until a deadline, e.g. "3d 4h", "17h 05m", "ended". */
export function until(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "—";
  let s = Math.floor((new Date(iso).getTime() - now) / 1000);
  if (s <= 0) return "ended";
  const d = Math.floor(s / 86400);
  s -= d * 86400;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s - h * 3600) / 60);
  if (d >= 60) return `${Math.round(d / 30)}mo`;
  if (d > 0) return `${d}d ${h}h`;
  return `${h}h ${String(m).padStart(2, "0")}m`;
}

export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "never";
  const s = Math.floor((now - new Date(iso).getTime()) / 1000);
  if (s < 60) return `${Math.max(s, 0)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export function date(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "2-digit", timeZone: "UTC" });
}

export function dateTime(iso: string | number | null | undefined): string {
  if (iso === null || iso === undefined) return "—";
  const d = typeof iso === "number" ? new Date(iso * 1000) : new Date(iso);
  return d.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
    hour12: false,
  });
}

export function tone(n: number | null | undefined): string {
  if (n === null || n === undefined || n === 0) return "";
  return n > 0 ? "text-up" : "text-down";
}
