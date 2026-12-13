"""Order entry, portfolio and arbitrage P&L."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import trading
from ..bots.base import utcnow
from ..db import get_session
from ..models import ArbGroup, Market, TerminalOrder
from ..polymarket import data_api
from .auth import require_auth

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["trading"], dependencies=[Depends(require_auth)])


def _disabled(exc: Exception) -> HTTPException:
    return HTTPException(503, str(exc))


class OrderBody(BaseModel):
    market_id: str
    outcome_index: int = Field(ge=0)
    side: Literal["BUY", "SELL"]
    order_type: Literal["MARKET", "LIMIT"]
    price: float | None = Field(default=None, gt=0, lt=1)
    size: float | None = Field(default=None, gt=0)
    amount: float | None = Field(default=None, gt=0)
    pair_market_id: str | None = None
    arb_group_id: int | None = None

    @model_validator(mode="after")
    def check(self) -> "OrderBody":
        if self.order_type == "LIMIT" and (self.price is None or self.size is None):
            raise ValueError("Limit orders need price and size")
        if self.order_type == "MARKET" and self.side == "BUY" and self.amount is None:
            raise ValueError("Market buys need an amount in pUSD")
        if self.order_type == "MARKET" and self.side == "SELL" and self.size is None:
            raise ValueError("Market sells need a size in shares")
        return self


async def _arb_group(session: AsyncSession, a: str, b: str) -> ArbGroup:
    g = (
        await session.execute(
            select(ArbGroup)
            .where(
                ArbGroup.status == "open",
                or_(
                    (ArbGroup.market_a_id == a) & (ArbGroup.market_b_id == b),
                    (ArbGroup.market_a_id == b) & (ArbGroup.market_b_id == a),
                ),
            )
            .order_by(ArbGroup.id.desc())
        )
    ).scalars().first()
    if g is None:
        g = ArbGroup(market_a_id=a, market_b_id=b)
        session.add(g)
        await session.flush()
    return g


@router.post("/orders")
async def place_order(body: OrderBody, session: AsyncSession = Depends(get_session)) -> dict:
    m = await session.get(Market, body.market_id)
    if m is None:
        raise HTTPException(404, "Market not found")
    if m.status != "active":
        raise HTTPException(400, "Market is not active")
    if body.outcome_index >= len(m.asset_ids):
        raise HTTPException(400, "Unknown outcome")

    group_id = body.arb_group_id
    if group_id is None and body.pair_market_id and body.pair_market_id != m.id:
        if await session.get(Market, body.pair_market_id) is None:
            raise HTTPException(404, "Pair market not found")
        group_id = (await _arb_group(session, m.id, body.pair_market_id)).id

    order = TerminalOrder(
        arb_group_id=group_id,
        market_id=m.id,
        asset_id=m.asset_ids[body.outcome_index],
        outcome=str(m.outcomes[body.outcome_index]),
        side=body.side,
        order_type=body.order_type,
        price=body.price,
        size=body.size,
        amount=body.amount,
    )
    session.add(order)
    await session.flush()
    try:
        res = await trading.place_order(
            asset_id=order.asset_id,
            side=body.side,
            order_type=body.order_type,
            price=body.price,
            size=body.size,
            amount=body.amount,
        )
    except trading.TradingDisabled as exc:
        await session.rollback()
        raise _disabled(exc) from None
    except Exception as exc:
        log.exception("order failed")
        order.status, order.error = "error", repr(exc)
        await session.commit()
        raise HTTPException(502, f"Polymarket rejected the request: {exc}") from None

    if res["ok"]:
        order.pm_order_id = res["order_id"]
        order.status = res["status"]
        order.filled_size = res["filled_size"]
        order.filled_cost = res["filled_cost"]
    else:
        order.status, order.error = "rejected", res["error"]
    order.synced_at = utcnow()
    await session.commit()
    return {"ok": res["ok"], "order_id": order.id, "pm_order_id": order.pm_order_id, "status": order.status,
            "error": order.error, "arb_group_id": group_id, "filled_size": order.filled_size}


@router.get("/orders/open")
async def open_orders() -> list[dict]:
    try:
        return await trading.open_orders()
    except trading.TradingDisabled as exc:
        raise _disabled(exc) from None


@router.delete("/orders/{pm_order_id}")
async def cancel_order(pm_order_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    try:
        res = await trading.cancel(pm_order_id)
    except trading.TradingDisabled as exc:
        raise _disabled(exc) from None
    if pm_order_id in res["canceled"]:
        o = (await session.execute(select(TerminalOrder).where(TerminalOrder.pm_order_id == pm_order_id))).scalars().first()
        if o:
            o.status = "canceled"
            await session.commit()
    return res


@router.get("/orders/terminal")
async def terminal_orders(limit: int = 100, session: AsyncSession = Depends(get_session)) -> list[dict]:
    rows = (
        await session.execute(
            select(TerminalOrder, Market.question)
            .join(Market, Market.id == TerminalOrder.market_id)
            .order_by(TerminalOrder.id.desc())
            .limit(limit)
        )
    ).all()
    return [_order_dict(o, q) for o, q in rows]


def _order_dict(o: TerminalOrder, question: str | None = None) -> dict:
    return {
        "id": o.id, "arb_group_id": o.arb_group_id, "market_id": o.market_id, "question": question,
        "outcome": o.outcome, "side": o.side, "order_type": o.order_type, "price": o.price, "size": o.size,
        "amount": o.amount, "pm_order_id": o.pm_order_id, "status": o.status, "error": o.error,
        "filled_size": o.filled_size, "filled_cost": o.filled_cost, "created_at": o.created_at,
    }


async def _sync_live_orders(session: AsyncSession) -> None:
    """Refresh fills of resting limit orders placed from the terminal."""
    live = (
        await session.execute(
            select(TerminalOrder).where(TerminalOrder.status.in_(("live", "delayed")), TerminalOrder.pm_order_id.is_not(None))
        )
    ).scalars().all()
    for o in live:
        info = await trading.order_fill(o.pm_order_id)
        if info is None:
            continue
        o.filled_size = info["size_matched"]
        px = info["price"] or o.price or 0
        o.filled_cost = o.filled_size * px * (1 if o.side == "BUY" else -1)
        status = (info["status"] or "").lower()
        if status in ("matched", "canceled", "cancelled"):
            o.status = "matched" if status == "matched" else "canceled"
        o.synced_at = utcnow()
    await session.commit()


def _outcome_value(m: Market, outcome: str) -> float | None:
    if m.resolved_outcome is not None:
        return 1.0 if m.resolved_outcome == outcome else 0.0
    try:
        idx = [str(x) for x in m.outcomes].index(outcome)
        return m.outcome_prices[idx]
    except (ValueError, IndexError):
        return None


@router.get("/arbitrage")
async def arbitrage(session: AsyncSession = Depends(get_session)) -> dict:
    try:
        await _sync_live_orders(session)
    except trading.TradingDisabled:
        pass
    except Exception as exc:
        log.warning("order sync failed: %r", exc)

    groups = (await session.execute(select(ArbGroup).order_by(ArbGroup.id.desc()))).scalars().all()
    if not groups:
        return {"groups": [], "total_pnl": 0.0, "total_cost": 0.0}
    orders = (
        await session.execute(select(TerminalOrder).where(TerminalOrder.arb_group_id.in_([g.id for g in groups])))
    ).scalars().all()
    market_ids = {g.market_a_id for g in groups} | {g.market_b_id for g in groups}
    markets = {m.id: m for m in (await session.execute(select(Market).where(Market.id.in_(market_ids)))).scalars()}

    by_group: dict[int, list[TerminalOrder]] = {}
    for o in orders:
        by_group.setdefault(o.arb_group_id, []).append(o)

    out, total_pnl, total_cost = [], 0.0, 0.0
    for g in groups:
        legs: dict[tuple[str, str], dict] = {}
        for o in by_group.get(g.id, []):
            leg = legs.setdefault((o.market_id, o.outcome), {"market_id": o.market_id, "outcome": o.outcome, "shares": 0.0, "cost": 0.0})
            leg["shares"] += o.filled_size if o.side == "BUY" else -o.filled_size
            leg["cost"] += o.filled_cost
        cost = value = 0.0
        for leg in legs.values():
            m = markets.get(leg["market_id"])
            px = _outcome_value(m, leg["outcome"]) if m else None
            leg["price"] = px
            leg["value"] = leg["shares"] * px if px is not None else None
            leg["pnl"] = (leg["value"] - leg["cost"]) if leg["value"] is not None else None
            cost += leg["cost"]
            value += leg["value"] or 0.0
        pnl = value - cost
        total_pnl += pnl
        total_cost += cost
        ma, mb = markets.get(g.market_a_id), markets.get(g.market_b_id)
        out.append(
            {
                "id": g.id,
                "status": g.status,
                "created_at": g.created_at,
                "market_a": {"id": g.market_a_id, "question": ma.question if ma else None, "status": ma.status if ma else None},
                "market_b": {"id": g.market_b_id, "question": mb.question if mb else None, "status": mb.status if mb else None},
                "legs": list(legs.values()),
                "orders": [_order_dict(o) for o in sorted(by_group.get(g.id, []), key=lambda x: x.id)],
                "cost": cost,
                "value": value,
                "pnl": pnl,
            }
        )
    return {"groups": out, "total_pnl": total_pnl, "total_cost": total_cost}


class GroupPatch(BaseModel):
    status: Literal["open", "closed"] | None = None
    note: str | None = None


@router.patch("/arbitrage/{group_id}")
async def patch_group(group_id: int, body: GroupPatch, session: AsyncSession = Depends(get_session)) -> dict:
    g = await session.get(ArbGroup, group_id)
    if g is None:
        raise HTTPException(404, "Group not found")
    if body.status:
        g.status = body.status
    if body.note is not None:
        g.note = body.note
    await session.commit()
    return {"ok": True}


@router.get("/portfolio/summary")
async def portfolio_summary() -> dict:
    wallet = trading.wallet_address()
    out: dict = {"trading_enabled": trading.get_settings().trading_enabled, "wallet": wallet,
                 "balance": None, "positions_value": None, "error": None}
    if not wallet:
        return out
    try:
        out["balance"] = await trading.balance()
    except trading.TradingDisabled:
        pass
    except Exception as exc:
        out["error"] = f"balance: {exc!r}"
    try:
        v = await data_api.portfolio_value(wallet)
        data = v.get("data") if isinstance(v, dict) else v
        if isinstance(data, list):
            data = data[0] if data else {}
        out["positions_value"] = float((data or {}).get("value") or 0)
    except Exception as exc:
        out["error"] = f"value: {exc!r}"
    return out


@router.get("/portfolio/positions")
async def portfolio_positions(status: str | None = None) -> list[dict]:
    wallet = trading.wallet_address()
    if not wallet:
        return []
    return await data_api.positions(wallet, status=status)


@router.get("/portfolio/activity")
async def portfolio_activity() -> list[dict]:
    wallet = trading.wallet_address()
    if not wallet:
        return []
    return await data_api.activity(wallet)
