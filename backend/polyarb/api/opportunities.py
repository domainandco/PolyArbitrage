"""Arbitrage opportunities found by the scanner bot."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..bots.base import utcnow
from ..db import get_session
from ..models import ArbOpportunity, BotState
from .auth import require_auth

router = APIRouter(prefix="/api", tags=["opportunities"], dependencies=[Depends(require_auth)])


def _annualized(o: ArbOpportunity) -> float | None:
    """Simple annualized return on the money tied up until the last leg ends."""
    if not o.end_date or not o.cost:
        return None
    days = (o.end_date - utcnow()).total_seconds() / 86400
    if days <= 0:
        return None
    return (o.profit / o.cost) * 365 / max(days, 1)


def _out(o: ArbOpportunity) -> dict:
    return {
        "id": o.id,
        "kind": o.kind,
        "event_id": o.event_id,
        "title": o.title,
        "category": o.category,
        "basis": o.basis,
        "legs": o.legs,
        "payout": o.payout,
        "best_cost": o.best_cost,
        "edge": o.edge,
        "size": o.size,
        "cost": o.cost,
        "fees": o.fees,
        "profit": o.profit,
        "peak_profit": o.peak_profit,
        "roi": o.profit / o.cost if o.cost else None,
        "annualized": _annualized(o),
        "min_order_ok": o.min_order_ok,
        "end_date": o.end_date,
        "status": o.status,
        "first_seen_at": o.first_seen_at,
        "last_seen_at": o.last_seen_at,
    }


@router.get("/opportunities")
async def list_opportunities(
    status: str = Query("live", pattern="^(live|gone)$"),
    kind: str | None = Query(None, pattern="^(ladder|all_no|all_yes)$"),
    limit: int = Query(200, le=500),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(ArbOpportunity).where(ArbOpportunity.status == status)
    if kind:
        stmt = stmt.where(ArbOpportunity.kind == kind)
    order = ArbOpportunity.profit.desc() if status == "live" else ArbOpportunity.last_seen_at.desc()
    rows = (await session.execute(stmt.order_by(order).limit(limit))).scalars().all()
    counts = dict(
        (await session.execute(select(ArbOpportunity.status, func.count()).group_by(ArbOpportunity.status))).all()
    )
    scanner = await session.get(BotState, "scanner")
    return {
        "items": [_out(o) for o in rows],
        "counts": {"live": counts.get("live", 0), "gone": counts.get("gone", 0)},
        "scanned_at": scanner.last_ok_at if scanner else None,
        "scanner": scanner.stats if scanner else None,
    }
