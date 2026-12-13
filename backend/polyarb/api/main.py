import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .. import trading
from ..config import get_settings
from ..db import init_db
from ..polymarket.http import get_http
from . import auth, markets, opportunities
from . import trading as trading_routes


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=get_settings().log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not get_settings().dashboard_password:
        logging.getLogger(__name__).warning("DASHBOARD_PASSWORD is empty: logins are refused until it is set")
    await init_db()
    yield
    await trading.close_client()
    await get_http().aclose()


app = FastAPI(title="PolyArbitrage", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(auth.router)
app.include_router(markets.router)
app.include_router(opportunities.router)
app.include_router(trading_routes.router)


@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True}
