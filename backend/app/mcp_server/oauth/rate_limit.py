"""
Per-IP rate limit for the SDK's OAuth endpoints (/register, /token, /authorize), which are plain ASGI routes that
slowapi's decorator cannot wrap. Counters go to the shared slowapi storage (Redis when RATE_LIMIT_STORAGE_URI is set).

Abuse control, not a safety control: when the counter storage fails the request is let through (logged), like the rest
of the platform's limits. The wrapper also publishes the caller's IP in `client_ip_var`, which the provider hashes into
`mcp_oauth_clients.registered_ip_hash` (the SDK does not pass the request to `register_client`).
"""
from __future__ import annotations

import logging
from contextvars import ContextVar

from limits import parse
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger("volta.mcp.oauth")

client_ip_var: ContextVar[str | None] = ContextVar("mcp_oauth_client_ip", default=None)
RETRY_AFTER_SECONDS = 60
_NAMESPACE = "mcp-oauth"


class PerIpRateLimit:
    def __init__(self, app: ASGIApp, *, limiter: Limiter, limit: str, endpoint: str) -> None:
        self._app = app
        self._limiter = limiter
        self._item = parse(limit)
        self._endpoint = endpoint

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        ip = get_remote_address(Request(scope))
        token = client_ip_var.set(ip)
        try:
            if scope.get("method") != "OPTIONS" and not self._allow(ip):
                await _too_many_requests()(scope, receive, send)
                return
            await self._app(scope, receive, send)
        finally:
            client_ip_var.reset(token)

    def _allow(self, ip: str) -> bool:
        try:
            return bool(self._limiter.limiter.hit(self._item, _NAMESPACE, self._endpoint, ip))
        except Exception:
            logger.warning("mcp oauth rate limit storage failed; allowing the request", exc_info=True)
            return True


def _too_many_requests() -> JSONResponse:
    return JSONResponse(
        {"error": "temporarily_unavailable", "error_description": "Too many requests. Try again in a minute."},
        status_code=429,
        headers={"Retry-After": str(RETRY_AFTER_SECONDS), "Cache-Control": "no-store"},
    )
