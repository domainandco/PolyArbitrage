"""Data API v2: price history and public wallet data (positions, activity, value)."""

from datetime import UTC, datetime
from typing import Any

from ..config import get_settings
from .http import get_http


async def price_history(token_id: str, *, interval: str = "1m", bucket_seconds: int | None = 3600) -> list[tuple[datetime, float]]:
    """Return [(timestamp, price)] oldest first.

    interval="1m" with 3600s buckets gives hourly data for the last 30 days;
    interval="max" (no bucket) gives the full history in 12h buckets.
    """
    s = get_settings()
    params: dict[str, Any] = {"token_id": token_id, "interval": interval}
    if bucket_seconds:
        params["bucket_seconds"] = bucket_seconds
    out: list[tuple[datetime, float]] = []
    data = await get_http().get(f"{s.data_api_url}/v2/prices-history", params=params)
    while True:
        for p in data.get("data") or []:
            try:
                out.append((datetime.fromtimestamp(int(p["timestamp"]), tz=UTC), float(p["price"])))
            except (KeyError, TypeError, ValueError):
                continue
        cursor = (data.get("pagination") or {}).get("next_cursor")
        if not cursor:
            return out
        data = await get_http().get(f"{s.data_api_url}/v2/prices-history", params={"token_id": token_id, "cursor": cursor})


async def _paged(path: str, params: dict[str, Any], max_items: int) -> list[dict]:
    s = get_settings()
    items: list[dict] = []
    cursor = None
    while len(items) < max_items:
        q = dict(params)
        if cursor:
            q = {"cursor": cursor, "user": params.get("user")}
        data = await get_http().get(f"{s.data_api_url}{path}", params=q)
        if isinstance(data, list):
            items.extend(data)
            break
        items.extend(data.get("data") or [])
        cursor = (data.get("pagination") or {}).get("next_cursor")
        if not cursor:
            break
    return items[:max_items]


async def positions(user: str, status: str | None = None, max_items: int = 500) -> list[dict]:
    params: dict[str, Any] = {"user": user, "limit": 100}
    if status:
        params["status"] = status
    return await _paged("/v2/positions", params, max_items)


async def activity(user: str, max_items: int = 200) -> list[dict]:
    return await _paged("/v2/activity", {"user": user, "limit": 100}, max_items)


async def portfolio_value(user: str) -> Any:
    s = get_settings()
    return await get_http().get(f"{s.data_api_url}/v2/value", params={"user": user})
