"""Opportunities finder: correlates markets inside each category.

1. Candidate pairs come from TF-IDF similarity of the market question plus event
   title (top-K neighbours per market above a minimum similarity).
2. Pairs must have start dates within `finder_start_window_days` of each other.
3. Both price series are aligned from the later market's start date (the "new
   market start date") to now / the earliest end date, sampled on a common grid
   (hourly for windows up to 30 days, 12-hourly beyond) and forward-filled.
4. Pearson correlation of price levels and of price changes is stored per pair,
   and each market gets `correlated_count` and `max_correlation` for sorting.
"""

import logging
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert

from ..config import get_settings
from ..db import session_scope
from ..models import Correlation, Event, Market, PricePoint
from .base import Bot, utcnow

log = logging.getLogger(__name__)

HOUR = 3600
HALF_DAY = 12 * HOUR


def candidate_pairs(texts: list[str], k: int, min_sim: float) -> dict[tuple[int, int], float]:
    if len(texts) < 2:
        return {}
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True, min_df=1)
    try:
        x = vec.fit_transform(texts)
    except ValueError:  # empty vocabulary
        return {}
    sim = (x @ x.T).tocsr()
    pairs: dict[tuple[int, int], float] = {}
    for i in range(sim.shape[0]):
        start, end = sim.indptr[i], sim.indptr[i + 1]
        cols, vals = sim.indices[start:end], sim.data[start:end]
        mask = (cols != i) & (vals >= min_sim)
        cols, vals = cols[mask], vals[mask]
        if len(cols) > k:
            top = np.argpartition(-vals, k)[:k]
            cols, vals = cols[top], vals[top]
        for j, v in zip(cols.tolist(), vals.tolist()):
            key = (i, j) if i < j else (j, i)
            if v > pairs.get(key, 0.0):
                pairs[key] = float(v)
    return pairs


def on_grid(ts: np.ndarray, px: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Last observation at or before each grid time (forward fill); NaN before the first."""
    idx = np.searchsorted(ts, grid, side="right") - 1
    out = px[np.clip(idx, 0, None)].astype(float)
    out[idx < 0] = np.nan
    return out


def _corr(a: np.ndarray, b: np.ndarray) -> float | None:
    if len(a) < 3 or np.std(a) < 1e-9 or np.std(b) < 1e-9:
        return None
    c = float(np.corrcoef(a, b)[0, 1])
    return None if np.isnan(c) else c


def correlate(
    sa: tuple[np.ndarray, np.ndarray],
    sb: tuple[np.ndarray, np.ndarray],
    start: datetime,
    end: datetime,
    min_points: int,
) -> dict | None:
    span = (end - start).total_seconds()
    if span <= 0:
        return None
    step = HOUR if span <= 31 * 86400 else HALF_DAY
    t0 = int(start.timestamp()) // step * step + step
    grid = np.arange(t0, int(end.timestamp()) + 1, step, dtype=np.int64)
    if len(grid) < min_points:
        return None
    a, b = on_grid(*sa, grid), on_grid(*sb, grid)
    ok = ~(np.isnan(a) | np.isnan(b))
    if ok.sum() < min_points:
        return None
    a, b = a[ok], b[ok]
    return {
        "price_corr": _corr(a, b),
        "return_corr": _corr(np.diff(a), np.diff(b)),
        "n_points": int(ok.sum()),
        "bucket_seconds": step,
    }


class FinderBot(Bot):
    name = "finder"

    def __init__(self) -> None:
        super().__init__()
        self.settings = get_settings()
        self.interval = self.settings.finder_interval_s

    async def load_series(self, ids: list[str]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        out: dict[str, tuple[list, list]] = defaultdict(lambda: ([], []))
        async with session_scope() as session:
            for i in range(0, len(ids), 2000):
                res = await session.execute(
                    select(PricePoint.market_id, PricePoint.ts, PricePoint.price)
                    .where(PricePoint.market_id.in_(ids[i : i + 2000]))
                    .order_by(PricePoint.market_id, PricePoint.ts)
                )
                for mid, ts, price in res:
                    out[mid][0].append(int(ts.timestamp()))
                    out[mid][1].append(price)
        return {k: (np.asarray(t, dtype=np.int64), np.asarray(p, dtype=float)) for k, (t, p) in out.items()}

    async def process_category(self, category: str, run_started: datetime) -> int:
        s = self.settings
        async with session_scope() as session:
            rows = (
                await session.execute(
                    select(
                        Market.id, Market.question, Market.event_id, Market.start_date, Market.end_date,
                        Market.outcome_prices, Event.title,
                    )
                    .join(Event, Event.id == Market.event_id, isouter=True)
                    .where(Market.status == "active", Market.category == category)
                )
            ).all()
        if len(rows) < 2:
            return 0

        texts = [f"{r.title or ''} {r.question}" for r in rows]
        pairs = candidate_pairs(texts, s.finder_neighbors, s.finder_min_semantic)
        window = timedelta(days=s.finder_start_window_days)
        now = utcnow()

        kept: list[tuple[int, int, float]] = []
        for (i, j), sim in pairs.items():
            a, b = rows[i], rows[j]
            if a.start_date and b.start_date and abs(a.start_date - b.start_date) > window:
                continue
            kept.append((i, j, sim))
        if not kept:
            await self._clear_stale(category, run_started)
            return 0

        involved = sorted({rows[i].id for i, _, _ in kept} | {rows[j].id for _, j, _ in kept})
        series = await self.load_series(involved)
        empty = (np.zeros(0, dtype=np.int64), np.zeros(0))

        values = []
        for i, j, sim in kept:
            a, b = rows[i], rows[j]
            if a.id > b.id:
                a, b = b, a
            starts = [d for d in (a.start_date, b.start_date) if d]
            aligned = max(starts) if starts else now - timedelta(days=30)
            ends = [d for d in (a.end_date, b.end_date, now) if d]
            end = min(ends)
            res = correlate(series.get(a.id, empty), series.get(b.id, empty), aligned, end, s.finder_min_points) or {}
            pa = a.outcome_prices[0] if a.outcome_prices else None
            pb = b.outcome_prices[0] if b.outcome_prices else None
            values.append(
                {
                    "market_a_id": a.id,
                    "market_b_id": b.id,
                    "category": category,
                    "semantic_score": round(sim, 4),
                    "price_corr": res.get("price_corr"),
                    "return_corr": res.get("return_corr"),
                    "n_points": res.get("n_points", 0),
                    "bucket_seconds": res.get("bucket_seconds", HOUR),
                    "aligned_start": aligned,
                    "window_end": end,
                    "same_event": bool(a.event_id and a.event_id == b.event_id),
                    "price_gap": (pa - pb) if pa is not None and pb is not None else None,
                    "computed_at": run_started,
                }
            )

        async with session_scope() as session:
            for k in range(0, len(values), 2000):
                stmt = insert(Correlation).values(values[k : k + 2000])
                cols = [c for c in values[0] if c not in ("market_a_id", "market_b_id")]
                await session.execute(
                    stmt.on_conflict_do_update(constraint="uq_correlation_pair", set_={c: stmt.excluded[c] for c in cols})
                )
        await self._clear_stale(category, run_started)
        return len(values)

    async def _clear_stale(self, category: str, run_started: datetime) -> None:
        async with session_scope() as session:
            await session.execute(
                delete(Correlation).where(Correlation.category == category, Correlation.computed_at < run_started)
            )

    async def refresh_market_scores(self) -> None:
        threshold = self.settings.correlation_threshold
        async with session_scope() as session:
            await session.execute(
                text(
                    """
                    WITH sides AS (
                        SELECT market_a_id AS mid, price_corr FROM correlations
                        UNION ALL
                        SELECT market_b_id AS mid, price_corr FROM correlations
                    ), agg AS (
                        SELECT mid,
                               COUNT(*) FILTER (WHERE abs(price_corr) >= :t) AS cnt,
                               (ARRAY_AGG(price_corr ORDER BY abs(price_corr) DESC NULLS LAST))[1] AS mx
                        FROM sides GROUP BY mid
                    )
                    UPDATE markets m
                    SET correlated_count = COALESCE(agg.cnt, 0), max_correlation = agg.mx
                    FROM markets m2 LEFT JOIN agg ON agg.mid = m2.id
                    WHERE m.id = m2.id AND m.status = 'active'
                      AND (m.correlated_count IS DISTINCT FROM COALESCE(agg.cnt, 0)
                           OR m.max_correlation IS DISTINCT FROM agg.mx)
                    """
                ),
                {"t": threshold},
            )

    async def run_once(self) -> None:
        run_started = datetime.now(UTC)
        async with session_scope() as session:
            categories = list(
                (await session.execute(select(Market.category).where(Market.status == "active").distinct())).scalars()
            )
        total = 0
        per_cat = {}
        for cat in categories:
            if self.stop.is_set():
                return
            n = await self.process_category(cat, run_started)
            per_cat[cat] = n
            total += n
            log.info("finder: %s -> %d pairs", cat, n)
        await self.refresh_market_scores()
        self.stats.update({"last_pairs": total, "per_category": per_cat})
