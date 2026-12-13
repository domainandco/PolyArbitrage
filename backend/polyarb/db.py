import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import get_settings

_settings = get_settings()

engine = create_async_engine(_settings.database_url, pool_size=10, max_overflow=10, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

# Arbitrary constant used as a Postgres advisory lock key while creating tables,
# so the API and the four bots can all start at once without racing.
_SCHEMA_LOCK_KEY = 4_215_870_331

# create_all only creates missing tables; columns added after a table first
# shipped are listed here as (table, column, type). ALTER TABLE takes an
# exclusive lock even with IF NOT EXISTS, so it only runs for missing columns.
_ADDED_COLUMNS = (
    ("events", "neg_risk_augmented", "BOOLEAN DEFAULT FALSE"),
    ("events", "open_market_count", "INTEGER"),
    ("markets", "neg_risk_other", "BOOLEAN DEFAULT FALSE"),
    ("markets", "group_item_title", "VARCHAR(256)"),
    ("markets", "fee_rate", "DOUBLE PRECISION"),
    ("markets", "fee_exponent", "DOUBLE PRECISION"),
)


async def _init_once() -> None:
    from .models import Base

    async with engine.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _SCHEMA_LOCK_KEY})
        await conn.run_sync(Base.metadata.create_all)
        have = {
            (t, c)
            for t, c in await conn.execute(
                text("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = current_schema()")
            )
        }
        for table, column, ddl in _ADDED_COLUMNS:
            if (table, column) not in have:
                await conn.execute(text("SET LOCAL lock_timeout = '10s'"))
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {ddl}"))


async def init_db() -> None:
    # A migration can hit a deadlock or lock timeout while other services are busy; retry.
    for attempt in range(5):
        try:
            await _init_once()
            return
        except DBAPIError:
            if attempt == 4:
                raise
            await asyncio.sleep(2 + attempt * 3)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
