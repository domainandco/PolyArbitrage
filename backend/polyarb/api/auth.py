"""Single-password dashboard auth with a signed, HttpOnly session cookie."""

import asyncio
import hashlib
import hmac
import logging
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel

from ..config import get_settings

log = logging.getLogger(__name__)
COOKIE = "polyarb_session"
router = APIRouter(prefix="/api/auth", tags=["auth"])

_failures: dict[str, list[float]] = defaultdict(list)


def _serializer() -> URLSafeTimedSerializer:
    s = get_settings()
    secret = s.session_secret or hashlib.sha256(f"polyarb:{s.dashboard_password}".encode()).hexdigest()
    return URLSafeTimedSerializer(secret, salt="polyarb-session")


def require_auth(request: Request) -> None:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Not authenticated")
    try:
        _serializer().loads(token, max_age=get_settings().session_max_age_hours * 3600)
    except (BadSignature, SignatureExpired):
        raise HTTPException(401, "Session expired") from None


class LoginBody(BaseModel):
    password: str


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response) -> dict:
    s = get_settings()
    if not s.dashboard_password:
        raise HTTPException(503, "DASHBOARD_PASSWORD is not configured")
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0].strip()
    now = time.time()
    _failures[ip] = [t for t in _failures[ip] if now - t < 900]
    if len(_failures[ip]) >= 10:
        raise HTTPException(429, "Too many attempts, try again later")
    if not hmac.compare_digest(body.password.encode(), s.dashboard_password.encode()):
        _failures[ip].append(now)
        await asyncio.sleep(1.0)
        raise HTTPException(401, "Wrong password")
    _failures.pop(ip, None)
    response.set_cookie(
        COOKIE,
        _serializer().dumps({"t": int(now)}),
        max_age=s.session_max_age_hours * 3600,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me", dependencies=[Depends(require_auth)])
async def me() -> dict:
    return {"ok": True, "trading_enabled": get_settings().trading_enabled}
