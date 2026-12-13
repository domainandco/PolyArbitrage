"""Market discovery: finds new markets, stores them and backfills their price history."""

import asyncio
import logging
import time
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from ..categories import classify, is_excluded, tag_slugs
from ..config import get_settings
from ..db import session_scope
from ..models import Event, Market
from ..polymarket import data_api, gamma
from .base import Bot, record_prices, utcnow

log = logging.getLogger(__name__)

# Columns refreshed when an already-known market shows up again in discovery.
_REFRESH = (
    "question", "description", "image", "outcomes", "asset_ids", "outcome_prices", "best_bid", "best_ask",
    "last_trade_price", "price_change_24h", "volume", "volume_24h", "liquidity", "neg_risk", "tick_size",
    "min_order_size", "version", "end_date", "category", "event_id", "neg_risk_other", "group_item_title",
    "fee_rate", "fee_exponent",
)


def accept_market(m: dict, min_lifetime_h: float) -> bool:
    if not (m["_active"] and not m["_closed"] and m["_tradable"]):
        return False
    if not m["asset_ids"] or len(m["asset_ids"]) != len(m["outcomes"]):
        return False
    starts = [d for d in (m["start_date"], m["_event_start"]) if d]
    if m["end_date"] and starts and min_lifetime_h > 0:
        if (m["end_date"] - max(starts)) < timedelta(hours=min_lifetime_h):
            return False
    if m["end_date"] and m["end_date"] <= utcnow():
        return False
    return True


async def ingest_events(events: list[dict]) -> tuple[int, int]:
    """Upsert events and their markets. Returns (markets_seen, markets_new)."""
    s = get_settings()
    event_rows, market_rows = [], []
    for e in events:
        slugs = tag_slugs(e.get("tags"))
        if is_excluded(slugs):
            continue
        category = classify(slugs)
        event_rows.append(
            {
                "id": str(e["id"]),
                "slug": e.get("slug") or "",
                "title": e.get("title") or "",
                "category": category,
                "tags": slugs,
                "neg_risk": bool(e.get("negRisk") or e.get("enableNegRisk")),
                "neg_risk_augmented": bool(e.get("negRiskAugmented")),
                "open_market_count": sum(1 for x in e.get("markets") or [] if x.get("active") and not x.get("closed")),
            }
        )
        for raw in e.get("markets") or []:
            m = gamma.parse_market(raw)
            if not accept_market(m, s.min_market_lifetime_hours):
                continue
            row = {k: v for k, v in m.items() if not k.startswith("_")}
            row["category"] = category
            row["event_id"] = str(e["id"])
            market_rows.append(row)
    if not market_rows:
        return 0, 0

    now = utcnow()
    async with session_scope() as session:
        # Only keep events that own at least one accepted market.
        used = {r["event_id"] for r in market_rows}
        event_rows = [r for r in event_rows if r["id"] in used]
        stmt = insert(Event).values(event_rows)
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["id"],
                set_={
                    k: stmt.excluded[k]
                    for k in ("slug", "title", "category", "tags", "neg_risk", "neg_risk_augmented", "open_market_count")
                },
            )
        )
        ids = [r["id"] for r in market_rows]
        known = set((await session.execute(select(Market.id).where(Market.id.in_(ids)))).scalars())
        new_rows = [r for r in market_rows if r["id"] not in known]
        for i in range(0, len(market_rows), 1000):
            chunk = market_rows[i : i + 1000]
            stmt = insert(Market).values(chunk)
            await session.execute(
                stmt.on_conflict_do_update(index_elements=["id"], set_={k: stmt.excluded[k] for k in _REFRESH})
            )
        await record_prices(
            session,
            [(r["id"], now, r["outcome_prices"][0]) for r in market_rows if r["outcome_prices"] and r["outcome_prices"][0] is not None],
        )
    return len(market_rows), len(new_rows)


class DiscoveryBot(Bot):
    name = "discovery"

    def __init__(self) -> None:
        super().__init__()
        self.settings = get_settings()
        self.interval = self.settings.discovery_interval_s

    async def full_sweep(self) -> tuple[int, int]:
        seen = new = 0
        batch: list[dict] = []
        async for e in gamma.iter_active_events():
            batch.append(e)
            if len(batch) >= 200:
                a, b = await ingest_events(batch)
                seen, new = seen + a, new + b
                batch = []
        if batch:
            a, b = await ingest_events(batch)
            seen, new = seen + a, new + b
        return seen, new

    async def incremental(self) -> tuple[int, int]:
        """Newest events first; stop at the first page that holds no unknown event."""
        seen = new = 0
        for page in range(10):
            events = await gamma.newest_events(limit=50, offset=page * 50)
            if not events:
                break
            ids = [str(e["id"]) for e in events]
            async with session_scope() as session:
                known = set((await session.execute(select(Event.id).where(Event.id.in_(ids)))).scalars())
            a, b = await ingest_events(events)
            seen, new = seen + a, new + b
            if len(known) == len(ids):
                break
        return seen, new

    async def backfill_one(self, market_id: str, asset_id: str, start) -> int:
        points = await data_api.price_history(asset_id, interval="1m", bucket_seconds=3600)
        if start is None or start < utcnow() - timedelta(days=29):
            points = await data_api.price_history(asset_id, interval="max", bucket_seconds=None) + points
        async with session_scope() as session:
            await record_prices(session, [(market_id, ts, p) for ts, p in points], overwrite=False)
            await session.execute(update(Market).where(Market.id == market_id).values(history_backfilled_at=utcnow()))
        return len(points)

    async def backfill(self, budget_s: float) -> int:
        deadline = time.monotonic() + budget_s
        done = 0
        sem = asyncio.Semaphore(6)

        async def one(mid: str, aid: str, start) -> None:
            nonlocal done
            async with sem:
                try:
                    await self.backfill_one(mid, aid, start)
                    done += 1
                except Exception as exc:  # a single bad market must not stop the batch
                    log.warning("backfill %s failed: %r", mid, exc)
                    async with session_scope() as session:
                        await session.execute(update(Market).where(Market.id == mid).values(history_backfilled_at=utcnow()))

        while time.monotonic() < deadline and not self.stop.is_set():
            async with session_scope() as session:
                rows = (
                    await session.execute(
                        select(Market.id, Market.asset_ids, Market.start_date)
                        .where(Market.status == "active", Market.history_backfilled_at.is_(None))
                        .order_by(Market.volume_24h.desc())
                        .limit(self.settings.backfill_batch)
                    )
                ).all()
            if not rows:
                break
            await asyncio.gather(*(one(r.id, r.asset_ids[0], r.start_date) for r in rows if r.asset_ids))
        return done

    async def run_once(self) -> None:
        started = time.monotonic()
        last_full = self.stats.get("last_full_sweep_ts", 0)
        if time.time() - last_full > self.settings.discovery_full_sweep_every_s:
            seen, new = await self.full_sweep()
            self.stats["last_full_sweep_ts"] = time.time()
            mode = "full"
        else:
            seen, new = await self.incremental()
            mode = "incremental"
        log.info("discovery %s sweep: %d markets seen, %d new", mode, seen, new)
        self.stats.update({"last_mode": mode, "last_seen": seen, "last_new": new})
        self.stats["total_new"] = self.stats.get("total_new", 0) + new

        budget = max(30.0, self.interval * 0.85 - (time.monotonic() - started))
        filled = await self.backfill(budget)
        self.stats["last_backfilled"] = filled
        log.info("discovery backfilled price history for %d markets", filled)
