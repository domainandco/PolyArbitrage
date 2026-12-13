import asyncio
import logging
import signal
import time
import traceback
from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert

from ..db import init_db, session_scope
from ..models import BotState, PricePoint
from ..polymarket.http import get_http

log = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(UTC)


def hour_bucket(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


async def record_prices(session, rows: list[tuple[str, datetime, float]], *, overwrite: bool = True) -> None:
    """Upsert (market_id, ts, price); ts is floored to the hour so storage stays bounded."""
    dedup: dict[tuple[str, datetime], float] = {}
    for market_id, ts, price in rows:
        if price is None:
            continue
        dedup[(market_id, hour_bucket(ts))] = float(price)
    if not dedup:
        return
    values = [{"market_id": m, "ts": t, "price": p} for (m, t), p in dedup.items()]
    for i in range(0, len(values), 5000):
        stmt = insert(PricePoint).values(values[i : i + 5000])
        if overwrite:
            stmt = stmt.on_conflict_do_update(index_elements=["market_id", "ts"], set_={"price": stmt.excluded.price})
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=["market_id", "ts"])
        await session.execute(stmt)


async def save_state(name: str, *, ok: bool, error: str | None = None, stats: dict | None = None) -> None:
    now = utcnow()
    values = {"name": name, "last_run_at": now, "last_error": error, "stats": stats or {}}
    if ok:
        values["last_ok_at"] = now
    async with session_scope() as s:
        stmt = insert(BotState).values(**values)
        update = {k: v for k, v in values.items() if k != "name"}
        await s.execute(stmt.on_conflict_do_update(index_elements=["name"], set_=update))


async def load_state(name: str) -> BotState | None:
    async with session_scope() as s:
        return await s.get(BotState, name)


class Bot:
    """Runs run_once() forever, every `interval` seconds, recording a heartbeat."""

    name = "bot"
    interval = 60.0

    def __init__(self) -> None:
        self.stop = asyncio.Event()
        self.stats: dict = {}

    async def run_once(self) -> None:  # pragma: no cover - implemented by subclasses
        raise NotImplementedError

    async def sleep(self, seconds: float) -> bool:
        """Sleep unless asked to stop; returns False when stopping."""
        try:
            await asyncio.wait_for(self.stop.wait(), timeout=max(seconds, 0))
            return False
        except TimeoutError:
            return True

    async def main(self) -> None:
        await init_db()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                loop.add_signal_handler(sig, self.stop.set)
            except NotImplementedError:
                pass
        prev = await load_state(self.name)
        if prev and prev.stats:
            self.stats = dict(prev.stats)
        log.info("%s started", self.name)
        last_saved = 0.0
        while not self.stop.is_set():
            started = time.monotonic()
            try:
                await self.run_once()
                self.stats["requests"] = get_http().request_count
                # Fast-looping bots (the updater) only write a heartbeat every 10s.
                if time.monotonic() - last_saved >= 10 or self.interval >= 10:
                    await save_state(self.name, ok=True, stats=self.stats)
                    last_saved = time.monotonic()
            except Exception as exc:  # keep the bot alive; record the failure
                log.exception("%s run failed", self.name)
                await save_state(self.name, ok=False, error=f"{exc!r}\n{traceback.format_exc()[-2000:]}", stats=self.stats)
            elapsed = time.monotonic() - started
            if not await self.sleep(self.interval - elapsed):
                break
        await get_http().aclose()
        log.info("%s stopped", self.name)
