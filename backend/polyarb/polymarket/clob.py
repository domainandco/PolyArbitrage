"""Public CLOB endpoints (order books)."""

from ..config import get_settings
from .http import get_http


async def order_books(asset_ids: list[str]) -> list[dict]:
    if not asset_ids:
        return []
    s = get_settings()
    return await get_http().post(f"{s.clob_url}/books", json=[{"token_id": a} for a in asset_ids])
