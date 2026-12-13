"""Polite HTTP access to Polymarket: per-host token buckets, retries and 429 back-off."""

import asyncio
import logging
import random
import time
from typing import Any

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)


class TokenBucket:
    def __init__(self, rate: float, burst: float | None = None) -> None:
        self.rate = max(rate, 0.05)
        self.capacity = burst if burst is not None else max(1.0, rate)
        self.tokens = self.capacity
        self.updated = time.monotonic()
        self.lock = asyncio.Lock()
        self.paused_until = 0.0

    async def acquire(self) -> None:
        async with self.lock:
            while True:
                now = time.monotonic()
                if now < self.paused_until:
                    await asyncio.sleep(self.paused_until - now)
                    continue
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                await asyncio.sleep((1 - self.tokens) / self.rate)

    def pause(self, seconds: float) -> None:
        self.paused_until = max(self.paused_until, time.monotonic() + seconds)


class PolyHttp:
    """One shared async client; every request waits for a token for its host."""

    def __init__(self) -> None:
        s = get_settings()
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=10.0),
            headers={"User-Agent": s.user_agent, "Accept-Encoding": "gzip"},
            http2=True,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        self.buckets = {
            httpx.URL(s.gamma_url).host: TokenBucket(s.gamma_rps),
            httpx.URL(s.clob_url).host: TokenBucket(s.clob_rps),
            httpx.URL(s.data_api_url).host: TokenBucket(s.data_api_rps),
        }
        self.request_count = 0

    async def request(self, method: str, url: str, *, retries: int = 4, **kw: Any) -> Any:
        host = httpx.URL(url).host
        bucket = self.buckets.get(host) or self.buckets.setdefault(host, TokenBucket(2.0))
        delay = 1.0
        for attempt in range(retries + 1):
            await bucket.acquire()
            self.request_count += 1
            try:
                resp = await self.client.request(method, url, **kw)
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                if attempt == retries:
                    raise
                log.warning("transport error %s %s: %s", method, url, exc)
                await asyncio.sleep(delay + random.random())
                delay = min(delay * 2, 30)
                continue

            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == retries:
                    resp.raise_for_status()
                retry_after = resp.headers.get("retry-after")
                wait = float(retry_after) if retry_after and retry_after.replace(".", "").isdigit() else delay
                if resp.status_code == 429:
                    log.warning("rate limited by %s, backing off %.1fs", host, wait)
                    bucket.pause(wait)
                await asyncio.sleep(wait + random.random())
                delay = min(delay * 2, 60)
                continue

            resp.raise_for_status()
            return resp.json()
        raise RuntimeError("unreachable")

    async def get(self, url: str, **kw: Any) -> Any:
        return await self.request("GET", url, **kw)

    async def post(self, url: str, **kw: Any) -> Any:
        return await self.request("POST", url, **kw)

    async def aclose(self) -> None:
        await self.client.aclose()


_http: PolyHttp | None = None


def get_http() -> PolyHttp:
    global _http
    if _http is None:
        _http = PolyHttp()
    return _http
