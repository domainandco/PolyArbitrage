"""Gamma API: events and markets metadata."""

import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from ..config import get_settings
from .http import get_http


def _loads(v: Any) -> list:
    if v is None:
        return []
    if isinstance(v, list):
        return v
    try:
        out = json.loads(v)
        return out if isinstance(out, list) else []
    except (TypeError, ValueError):
        return []


def _dt(v: Any) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def fee_params(m: dict) -> tuple[float | None, float | None]:
    """(rate, exponent) of the taker fee; (0, 1) when fees are off, None when unknown."""
    sched = m.get("feeSchedule")
    if isinstance(sched, dict) and sched.get("rate") is not None:
        return _f(sched.get("rate")), _f(sched.get("exponent")) or 1.0
    if m.get("feesEnabled") is False:
        return 0.0, 1.0
    return None, None


def parse_market(m: dict) -> dict:
    """Normalise a Gamma market into the columns of models.Market."""
    version = m.get("version")
    token_ids = _loads(m.get("clobTokenIds"))
    position_ids = m.get("positionIds") or []
    # Protocol V2 markets trade by position id, CTF markets by CLOB token id.
    asset_ids = [str(x) for x in (position_ids if version == "v2" and position_ids else token_ids)]
    prices = [_f(p) for p in _loads(m.get("outcomePrices"))]
    fee_rate, fee_exponent = fee_params(m)
    return {
        "id": str(m["id"]),
        "condition_id": m.get("conditionId"),
        "slug": m.get("slug") or "",
        "question": m.get("question") or "",
        "description": m.get("description"),
        "image": m.get("icon") or m.get("image"),
        "outcomes": _loads(m.get("outcomes")),
        "asset_ids": asset_ids,
        "outcome_prices": prices,
        "best_bid": _f(m.get("bestBid")),
        "best_ask": _f(m.get("bestAsk")),
        "last_trade_price": _f(m.get("lastTradePrice")),
        "price_change_24h": _f(m.get("oneDayPriceChange")),
        "volume": _f(m.get("volumeNum") or m.get("volume")) or 0.0,
        "volume_24h": _f(m.get("volume24hr")) or 0.0,
        "liquidity": _f(m.get("liquidityNum") or m.get("liquidity")) or 0.0,
        "neg_risk": bool(m.get("negRisk")),
        "neg_risk_other": bool(m.get("negRiskOther")),
        "group_item_title": (m.get("groupItemTitle") or None),
        "fee_rate": fee_rate,
        "fee_exponent": fee_exponent,
        "tick_size": _f(m.get("orderPriceMinTickSize")),
        "min_order_size": _f(m.get("orderMinSize")),
        "version": version,
        "start_date": _dt(m.get("startDate") or m.get("acceptingOrdersTimestamp") or m.get("createdAt")),
        "end_date": _dt(m.get("endDate")),
        # Recurring series (e.g. 5-minute "Up or Down") are created ahead of time;
        # eventStartTime is when the market's window really opens.
        "_event_start": _dt(m.get("eventStartTime")),
        "_closed": bool(m.get("closed")),
        "_active": bool(m.get("active")),
        "_tradable": bool(m.get("enableOrderBook")),
    }


def resolved_outcome(m: dict) -> str | None:
    """Outcome whose price settled at 1, if the market has resolved."""
    outcomes = _loads(m.get("outcomes"))
    prices = [_f(p) for p in _loads(m.get("outcomePrices"))]
    for name, price in zip(outcomes, prices):
        if price is not None and price >= 0.999:
            return str(name)
    return None


async def iter_active_events(page_size: int = 100) -> AsyncIterator[dict]:
    """Every active, open event via keyset pagination (offset paging is capped)."""
    s = get_settings()
    http = get_http()
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"limit": page_size, "active": "true", "closed": "false"}
        if cursor:
            params["after_cursor"] = cursor
        data = await http.get(f"{s.gamma_url}/events/keyset", params=params)
        events = data.get("events") or []
        for e in events:
            yield e
        cursor = data.get("next_cursor")
        if not cursor or not events:
            return


async def newest_events(limit: int = 50, offset: int = 0) -> list[dict]:
    s = get_settings()
    params = {"limit": limit, "offset": offset, "active": "true", "closed": "false", "order": "id", "ascending": "false"}
    return await get_http().get(f"{s.gamma_url}/events", params=params)


async def markets_by_ids(ids: list[str]) -> list[dict]:
    if not ids:
        return []
    s = get_settings()
    params = [("id", i) for i in ids] + [("limit", str(len(ids)))]
    return await get_http().get(f"{s.gamma_url}/markets", params=params)
