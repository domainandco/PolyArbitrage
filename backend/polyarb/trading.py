"""Trading through the Polymarket unified SDK (polymarket-client).

The secure client is created lazily on first use and shared by the API process.
It auto-detects the wallet type (Magic/email accounts are POLY_PROXY wallets).
"""

import asyncio
import logging
from decimal import Decimal
from typing import Any

from .config import get_settings

log = logging.getLogger(__name__)

_client: Any = None
_lock = asyncio.Lock()


class TradingDisabled(RuntimeError):
    pass


async def get_client() -> Any:
    global _client
    s = get_settings()
    if not s.trading_enabled:
        raise TradingDisabled("Set POLYMARKET_PRIVATE_KEY and POLYMARKET_WALLET_ADDRESS to enable trading.")
    if _client is not None:
        return _client
    async with _lock:
        if _client is None:
            from polymarket import AsyncSecureClient, RelayerApiKey

            kwargs: dict[str, Any] = {"private_key": s.polymarket_private_key, "wallet": s.polymarket_wallet_address}
            if s.polymarket_relayer_api_key and s.polymarket_relayer_api_key_address:
                kwargs["api_key"] = RelayerApiKey(
                    key=s.polymarket_relayer_api_key, address=s.polymarket_relayer_api_key_address
                )
            _client = await AsyncSecureClient.create(**kwargs)
            log.info("trading client ready: wallet=%s type=%s", _client.wallet, _client.wallet_type)
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None


def _dec(v: Any) -> float:
    return float(Decimal(str(v))) if v is not None else 0.0


async def place_order(
    *, asset_id: str, side: str, order_type: str, price: float | None, size: float | None, amount: float | None
) -> dict:
    """Place a LIMIT (price+size shares) or MARKET (amount pUSD for buys, size shares for sells) order."""
    c = await get_client()
    if order_type == "LIMIT":
        resp = await c.place_limit_order(asset_id=asset_id, side=side, price=str(price), size=str(size))
    elif side == "BUY":
        kw: dict[str, Any] = {"asset_id": asset_id, "side": "BUY", "amount": str(amount), "order_type": "FAK"}
        if price:
            kw["max_price"] = str(price)
        resp = await c.place_market_order(**kw)
    else:
        kw = {"asset_id": asset_id, "side": "SELL", "shares": str(size), "order_type": "FAK"}
        if price:
            kw["min_price"] = str(price)
        resp = await c.place_market_order(**kw)

    if not resp.ok:
        return {"ok": False, "status": "rejected", "error": f"{resp.code}: {resp.message}"}

    filled_size = filled_cost = 0.0
    if resp.status == "matched":
        making, taking = _dec(resp.making_amount), _dec(resp.taking_amount)
        # BUY: make pUSD, take shares. SELL: make shares, take pUSD.
        if side == "BUY":
            filled_size, filled_cost = taking, making
        else:
            filled_size, filled_cost = making, -taking
    return {
        "ok": True,
        "order_id": str(resp.order_id),
        "status": resp.status,
        "filled_size": filled_size,
        "filled_cost": filled_cost,
    }


async def order_fill(order_id: str) -> dict | None:
    """Current state of a resting order (size matched so far)."""
    c = await get_client()
    try:
        o = await c.get_order(order_id=order_id)
    except Exception as exc:
        log.debug("get_order %s failed: %r", order_id, exc)
        return None
    return {"status": o.status, "size_matched": _dec(o.size_matched), "price": _dec(o.price)}


async def cancel(order_id: str) -> dict:
    c = await get_client()
    r = await c.cancel_order(order_id=order_id)
    return {"canceled": [str(x) for x in r.canceled], "not_canceled": {str(k): v for k, v in r.not_canceled.items()}}


async def open_orders() -> list[dict]:
    c = await get_client()
    out = []
    async for page in c.list_open_orders():
        for o in page.items:
            out.append(
                {
                    "id": o.id,
                    "condition_id": o.condition_id,
                    "asset_id": o.asset_id,
                    "side": o.side,
                    "price": _dec(o.price),
                    "original_size": _dec(o.original_size),
                    "size_matched": _dec(o.size_matched),
                    "outcome": o.outcome,
                    "order_type": o.order_type,
                    "status": o.status,
                    "created_at": o.created_at.isoformat() if o.created_at else None,
                }
            )
    return out


async def balance() -> float:
    """Spendable collateral (pUSD), converted from 6-decimal base units."""
    c = await get_client()
    b = await c.get_balance_allowance(asset_type="COLLATERAL")
    return b.balance / 1_000_000


def wallet_address() -> str | None:
    return get_settings().polymarket_wallet_address or None
