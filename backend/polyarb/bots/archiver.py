"""Market archiver: every 5 minutes, marks markets past their end date as ended and archives them."""

import logging

from sqlalchemy import and_, delete, or_, select, update

from ..config import get_settings
from ..db import session_scope
from ..models import Correlation, Market
from ..polymarket import gamma
from .base import Bot, utcnow

log = logging.getLogger(__name__)


class ArchiverBot(Bot):
    name = "archiver"

    def __init__(self) -> None:
        super().__init__()
        self.interval = get_settings().archiver_interval_s

    async def run_once(self) -> None:
        now = utcnow()
        async with session_scope() as session:
            ids = list(
                (
                    await session.execute(
                        select(Market.id).where(
                            or_(
                                and_(Market.status == "active", Market.end_date.is_not(None), Market.end_date <= now),
                                Market.status == "ended",
                            )
                        )
                    )
                ).scalars()
            )
        archived = 0
        for i in range(0, len(ids), 100):
            chunk = ids[i : i + 100]
            try:
                raw = {str(r["id"]): r for r in await gamma.markets_by_ids(chunk)}
            except Exception as exc:  # resolution info is optional; archive anyway
                log.warning("gamma lookup failed while archiving: %r", exc)
                raw = {}
            async with session_scope() as session:
                for mid in chunk:
                    r = raw.get(mid)
                    values = {"status": "archived", "archived_at": now}
                    if r is not None:
                        values["resolved_outcome"] = gamma.resolved_outcome(r)
                        p = gamma.parse_market(r)
                        if p["outcome_prices"]:
                            values["outcome_prices"] = p["outcome_prices"]
                    await session.execute(update(Market).where(Market.id == mid).values(**values))
                    await session.execute(
                        update(Market).where(Market.id == mid, Market.ended_at.is_(None)).values(ended_at=now)
                    )
                await session.execute(
                    delete(Correlation).where(or_(Correlation.market_a_id.in_(chunk), Correlation.market_b_id.in_(chunk)))
                )
            archived += len(chunk)
        self.stats["last_archived"] = archived
        self.stats["archived_total"] = self.stats.get("archived_total", 0) + archived
        if archived:
            log.info("archived %d markets", archived)
