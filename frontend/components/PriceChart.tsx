"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { cents, dateTime } from "@/lib/format";

export type Series = { label: string; color: string; points: [number, number][] };

const H = 230;
const PAD = { l: 44, r: 12, t: 12, b: 24 };

function niceTicks(min: number, max: number, n = 4): number[] {
  const span = max - min || 0.01;
  const raw = span / n;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= n) ?? raw;
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(Number(v.toFixed(6)));
  return out;
}

function valueAt(points: [number, number][], t: number): number | null {
  let lo = 0;
  let hi = points.length - 1;
  if (hi < 0 || points[0][0] > t) return null;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (points[mid][0] <= t) lo = mid;
    else hi = mid - 1;
  }
  return points[lo][1];
}

export default function PriceChart({ series, marker, markerLabel }: { series: Series[]; marker?: number | null; markerLabel?: string }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(600);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    if (!wrap.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(240, e.contentRect.width)));
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, []);

  const view = useMemo(() => {
    const all = series.flatMap((s) => s.points);
    if (all.length < 2) return null;
    let t0 = Math.min(...all.map((p) => p[0]));
    const t1 = Math.max(...all.map((p) => p[0]));
    if (marker && marker > t0 && marker < t1) t0 = Math.min(t0, marker);
    let lo = Math.min(...all.map((p) => p[1]));
    let hi = Math.max(...all.map((p) => p[1]));
    const pad = Math.max((hi - lo) * 0.12, 0.01);
    lo = Math.max(0, lo - pad);
    hi = Math.min(1, hi + pad);
    const x = (t: number) => PAD.l + ((t - t0) / (t1 - t0 || 1)) * (w - PAD.l - PAD.r);
    const y = (p: number) => PAD.t + (1 - (p - lo) / (hi - lo || 1)) * (H - PAD.t - PAD.b);
    return { t0, t1, lo, hi, x, y };
  }, [series, w, marker]);

  if (!view) {
    return (
      <div ref={wrap} className="grid h-[230px] place-items-center font-sans text-ink-3">
        Price history appears here once the discovery bot has backfilled this market.
      </div>
    );
  }

  const { t0, t1, lo, hi, x, y } = view;
  const yTicks = niceTicks(lo, hi);
  const step = yTicks.length > 1 ? yTicks[1] - yTicks[0] : hi - lo;
  const yDigits = step * 100 >= 1 ? 0 : step * 100 >= 0.1 ? 1 : 2;
  const xTicks = Array.from({ length: 5 }, (_, i) => t0 + ((t1 - t0) * i) / 4);
  const hoverT = hover === null ? null : t0 + ((hover - PAD.l) / (w - PAD.l - PAD.r)) * (t1 - t0);

  return (
    <div ref={wrap} className="relative">
      <svg
        width={w}
        height={H}
        className="block"
        onMouseMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          const px = e.clientX - r.left;
          setHover(px >= PAD.l && px <= w - PAD.r ? px : null);
        }}
        onMouseLeave={() => setHover(null)}
        role="img"
        aria-label={`Price history for ${series.map((s) => s.label).join(" and ")}`}
      >
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={PAD.l} x2={w - PAD.r} y1={y(v)} y2={y(v)} stroke="var(--color-rule-2)" />
            <text x={PAD.l - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--color-ink-3)">
              {cents(v, yDigits)}
            </text>
          </g>
        ))}
        {xTicks.map((t, i) => (
          <text
            key={i}
            x={x(t)}
            y={H - 6}
            textAnchor={i === 0 ? "start" : i === 4 ? "end" : "middle"}
            fontSize="11"
            fill="var(--color-ink-3)"
          >
            {dateTime(Math.round(t))}
          </text>
        ))}
        {marker && marker >= t0 && marker <= t1 && (
          <g>
            <line x1={x(marker)} x2={x(marker)} y1={PAD.t} y2={H - PAD.b} stroke="var(--color-amber-deep)" strokeDasharray="4 3" />
            <text x={x(marker) + 4} y={PAD.t + 10} fontSize="11" fill="var(--color-amber-deep)">
              {markerLabel ?? "aligned start"}
            </text>
          </g>
        )}
        {series.map((s) => (
          <polyline
            key={s.label}
            fill="none"
            stroke={s.color}
            strokeWidth={1.6}
            strokeLinejoin="round"
            points={s.points.map(([t, p]) => `${x(t).toFixed(1)},${y(p).toFixed(1)}`).join(" ")}
          />
        ))}
        {hover !== null && hoverT !== null && (
          <g>
            <line x1={hover} x2={hover} y1={PAD.t} y2={H - PAD.b} stroke="var(--color-ink)" strokeWidth={0.75} />
            {series.map((s) => {
              const v = valueAt(s.points, hoverT);
              return v === null ? null : <circle key={s.label} cx={hover} cy={y(v)} r={3} fill={s.color} />;
            })}
          </g>
        )}
      </svg>
      {hover !== null && hoverT !== null && (
        <div
          className="num pointer-events-none absolute top-2 border border-ink bg-panel px-2 py-1 text-[12px]"
          style={{ left: Math.min(hover + 10, w - 190) }}
        >
          <div className="text-ink-2">{dateTime(Math.round(hoverT))} UTC</div>
          {series.map((s) => (
            <div key={s.label} className="flex items-center gap-2">
              <span className="inline-block h-0.5 w-3" style={{ background: s.color }} />
              <span className="max-w-[110px] truncate">{s.label}</span>
              <span className="ml-auto font-medium">{cents(valueAt(s.points, hoverT))}¢</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
