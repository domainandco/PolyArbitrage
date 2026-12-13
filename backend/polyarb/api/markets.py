"""Read-only market data for the terminal."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ..bots.base import utcnow
from ..categories import CATEGORIES, CATEGORY_NAMES, OTHER
from ..db import get_session
from ..models import BotState, Correlation, Event, Market, PricePoint
from ..polymarket import clob
from .auth import require_auth

router = APIRouter(prefix="/api", tags=["markets"], dependencies=[Depends(require_auth)])


def market_summary(m: Market, event_title: str | None = None) -> dict:
    return {
        "id": m.id,
        "question": m.question,
        "slug": m.slug,
        "event_id": m.event_id,
        "event_title": event_title,
        "category": m.category,
        "image": m.image,
        "outcomes": m.outcomes,
        "outcome_prices": m.outcome_prices,
        "best_bid": m.best_bid,
        "best_ask": m.best_ask,
        "last_trade_price": m.last_trade_price,
        "price_change_24h": m.price_change_24h,
        "volume": m.volume,
        "volume_24h": m.volume_24h,
        "liquidity": m.liquidity,
        "start_date": m.start_date,
        "end_date": m.end_date,
        "status": m.status,
        "resolved_outcome": m.resolved_outcome,
        "correlated_count": m.correlated_count,
        "max_correlation": m.max_correlation,
        "last_updated_at": m.last_updated_at,
    }


@router.get("/categories")
async def categories(session: AsyncSession = Depends(get_session)) -> list[dict]:
    rows = dict(
        (
            await session.execute(
                select(Market.category, func.count()).where(Market.status == "active").group_by(Market.category)
            )
        ).all()
    )
    order = [c[0] for c in CATEGORIES] + [OTHER[0]]
    return [{"slug": c, "name": CATEGORY_NAMES.get(c, c), "count": rows.get(c, 0)} for c in order if rows.get(c)]


@router.get("/markets")
async def list_markets(
    category: str | None = None,
    q: str | None = None,
    status: str = "active",
    sort: str = Query("correlated", pattern="^(correlated|deadline|volume|maxcorr|new)$"),
    limit: int = Query(100, le=500),
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(Market, Event.title).join(Event, Event.id == Market.event_id, isouter=True).where(Market.status == status)
    if category:
        stmt = stmt.where(Market.category == category)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Market.question.ilike(like), Event.title.ilike(like)))
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    end_nulls_last = case((Market.end_date.is_(None), 1), else_=0)
    order = {
        "correlated": [Market.correlated_count.desc(), end_nulls_last, Market.end_date.asc()],
        "deadline": [end_nulls_last, Market.end_date.asc(), Market.correlated_count.desc()],
        "volume": [Market.volume_24h.desc()],
        "maxcorr": [func.abs(Market.max_correlation).desc().nullslast(), Market.end_date.asc()],
        "new": [Market.discovered_at.desc()],
    }[sort]
    rows = (await session.execute(stmt.order_by(*order, Market.id).limit(limit).offset(offset))).all()
    return {"total": total, "items": [market_summary(m, t) for m, t in rows]}


async def _get_market(session: AsyncSession, market_id: str) -> tuple[Market, str | None]:
    row = (
        await session.execute(
            select(Market, Event.title).join(Event, Event.id == Market.event_id, isouter=True).where(Market.id == market_id)
        )
    ).first()
    if not row:
        raise HTTPException(404, "Market not found")
    return row[0], row[1]


@router.get("/markets/{market_id}")
async def market_detail(market_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    m, title = await _get_market(session, market_id)
    out = market_summary(m, title)
    out.update(
        {
            "description": m.description,
            "condition_id": m.condition_id,
            "asset_ids": m.asset_ids,
            "neg_risk": m.neg_risk,
            "tick_size": m.tick_size,
            "min_order_size": m.min_order_size,
            "discovered_at": m.discovered_at,
            "update_count": m.update_count,
            "polymarket_url": f"https://polymarket.com/market/{m.slug}",
        }
    )
    return out


@router.get("/markets/{market_id}/history")
async def market_history(market_id: str, days: int = Query(30, le=3650), session: AsyncSession = Depends(get_session)) -> list:
    since = utcnow() - timedelta(days=days)
    rows = (
        await session.execute(
            select(PricePoint.ts, PricePoint.price)
            .where(PricePoint.market_id == market_id, PricePoint.ts >= since)
            .order_by(PricePoint.ts)
        )
    ).all()
    return [[int(ts.timestamp()), p] for ts, p in rows]


@router.get("/markets/{market_id}/correlations")
async def market_correlations(market_id: str, session: AsyncSession = Depends(get_session)) -> list[dict]:
    other = aliased(Market)
    other_id = case((Correlation.market_a_id == market_id, Correlation.market_b_id), else_=Correlation.market_a_id)
    stmt = (
        select(Correlation, other, Event.title)
        .join(other, other.id == other_id)
        .join(Event, Event.id == other.event_id, isouter=True)
        .where(or_(Correlation.market_a_id == market_id, Correlation.market_b_id == market_id))
        .order_by(func.abs(Correlation.price_corr).desc().nullslast(), Correlation.semantic_score.desc())
        .limit(200)
    )
    out = []
    for c, o, title in (await session.execute(stmt)).all():
        flip = c.market_b_id == market_id
        out.append(
            {
                "market": market_summary(o, title),
                "price_corr": c.price_corr,
                "return_corr": c.return_corr,
                "semantic_score": c.semantic_score,
                "n_points": c.n_points,
                "bucket_seconds": c.bucket_seconds,
                "aligned_start": c.aligned_start,
                "window_end": c.window_end,
                "same_event": c.same_event,
                "price_gap": (-c.price_gap if flip and c.price_gap is not None else c.price_gap),
                "computed_at": c.computed_at,
            }
        )
    return out


@router.get("/markets/{market_id}/book")
async def market_book(market_id: str, depth: int = Query(15, le=50), session: AsyncSession = Depends(get_session)) -> list[dict]:
    m, _ = await _get_market(session, market_id)
    if m.status != "active":
        return []
    books = {str(b.get("asset_id")): b for b in await clob.order_books(m.asset_ids)}
    out = []
    for i, asset in enumerate(m.asset_ids):
        b = books.get(asset) or {}
        bids = sorted(((float(x["price"]), float(x["size"])) for x in b.get("bids", [])), key=lambda x: -x[0])[:depth]
        asks = sorted(((float(x["price"]), float(x["size"])) for x in b.get("asks", [])), key=lambda x: x[0])[:depth]
        out.append(
            {
                "outcome": m.outcomes[i] if i < len(m.outcomes) else str(i),
                "outcome_index": i,
                "asset_id": asset,
                "bids": bids,
                "asks": asks,
                "tick_size": float(b["tick_size"]) if b.get("tick_size") else m.tick_size,
                "min_order_size": float(b["min_order_size"]) if b.get("min_order_size") else m.min_order_size,
                "last_trade_price": float(b["last_trade_price"]) if b.get("last_trade_price") else None,
                "timestamp": b.get("timestamp"),
            }
        )
    return out


@router.get("/stats")
async def stats(session: AsyncSession = Depends(get_session)) -> dict:
    by_status = dict((await session.execute(select(Market.status, func.count()).group_by(Market.status))).all())
    pairs = (await session.execute(select(func.count()).select_from(Correlation))).scalar_one()
    strong = (await session.execute(select(func.count()).where(Market.status == "active", Market.correlated_count > 0))).scalar_one()
    backfilled = (
        await session.execute(select(func.count()).where(Market.status == "active", Market.history_backfilled_at.is_not(None)))
    ).scalar_one()
    points = (
        await session.execute(text("SELECT COALESCE(reltuples, 0)::bigint FROM pg_class WHERE relname = 'price_points'"))
    ).scalar()
    bots = [
        {
            "name": b.name,
            "last_run_at": b.last_run_at,
            "last_ok_at": b.last_ok_at,
            "last_error": (b.last_error or "").split("\n")[0] or None,
            "stats": b.stats,
        }
        for b in (await session.execute(select(BotState).order_by(BotState.name))).scalars()
    ]
    return {
        "markets": by_status,
        "pairs": pairs,
        "markets_with_correlations": strong,
        "history_backfilled": backfilled,
        "price_points": max(points or 0, 0),
        "bots": bots,
        "now": utcnow(),
    }
