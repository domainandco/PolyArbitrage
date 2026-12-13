"""Market updater: rotates through active markets, least recently updated first.

Each Gamma request refreshes up to `updater_batch` markets, so a full rotation of
~25k markets costs ~250 requests. Markets updated within `updater_min_interval_s`
are skipped, so when the queue is short the bot idles instead of hammering the API.
"""

import logging

from sqlalchemy import or_, select, update

from ..config import get_settings
from ..db import session_scope
from ..models import Market
from ..polymarket import gamma
from .base import Bot, record_prices, utcnow

log = logging.getLogger(__name__)

_FIELDS = (
    "outcome_prices", "best_bid", "best_ask", "last_trade_price", "price_change_24h", "volume", "volume_24h",
    "liquidity", "end_date", "tick_size", "min_order_size", "asset_ids", "outcomes", "fee_rate", "fee_exponent",
    "group_item_title",
)


class UpdaterBot(Bot):
    name = "updater"
    interval = 0  # paced by the rate limiter and the idle sleep below

    def __init__(self) -> None:
        super().__init__()
        self.settings = get_settings()

    async def run_once(self) -> None:
        from datetime import timedelta

        s = self.settings
        cutoff = utcnow() - timedelta(seconds=s.updater_min_interval_s)
        async with session_scope() as session:
            ids = list(
                (
                    await session.execute(
                        select(Market.id)
                        .where(
                            Market.status == "active",
                            or_(Market.last_updated_at.is_(None), Market.last_updated_at < cutoff),
                        )
                        .order_by(Market.last_updated_at.asc().nullsfirst(), Market.discovered_at.asc())
                        .limit(s.updater_batch)
                    )
                ).scalars()
            )
        if not ids:
            await self.sleep(s.updater_idle_sleep_s)
            return

        raw = await gamma.markets_by_ids(ids)
        now = utcnow()
        returned = set()
        points = []
        ended = 0
        async with session_scope() as session:
            for r in raw:
                m = gamma.parse_market(r)
                returned.add(m["id"])
                values = {k: m[k] for k in _FIELDS if m.get(k) is not None}
                values["last_updated_at"] = now
                values["update_count"] = Market.update_count + 1
                if m["_closed"] or not m["_active"]:
                    values["status"] = "ended"
                    values["ended_at"] = now
                    ended += 1
                await session.execute(update(Market).where(Market.id == m["id"]).values(**values))
                if m["outcome_prices"] and m["outcome_prices"][0] is not None:
                    points.append((m["id"], now, m["outcome_prices"][0]))
            missing = [i for i in ids if i not in returned]
            if missing:  # not returned by Gamma: push to the back of the queue
                await session.execute(update(Market).where(Market.id.in_(missing)).values(last_updated_at=now))
            await record_prices(session, points)

        self.stats["updated_total"] = self.stats.get("updated_total", 0) + len(returned)
        self.stats["last_batch"] = len(returned)
        self.stats["ended_total"] = self.stats.get("ended_total", 0) + ended
        log.debug("updated %d markets (%d ended, %d missing)", len(returned), ended, len(missing))
