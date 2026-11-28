"""
Browser session transport for the refresh token.

Browser clients opt in with the `X-Auth-Transport: cookie` header. The refresh token is then kept in an
httpOnly cookie (never readable by JavaScript) and left out of the JSON body; only the short-lived access token
is returned. Without the header the original body-based contract is unchanged.

CSRF: cookie-authenticated calls must carry the custom header (which forces a CORS preflight on cross-site
requests) and an `Origin` that passes the CORS allow-list. `SameSite=Strict` is the third layer.
"""
from __future__ import annotations

from fastapi import Request, Response

from app.core.config import settings
from app.core.cors import is_allowed_origin
from app.core.exceptions import ForbiddenError

TRANSPORT_HEADER = "X-Auth-Transport"
_SESSION_COOKIE_SUFFIX = "_persist"


def wants_cookie(request: Request) -> bool:
    return request.headers.get(TRANSPORT_HEADER, "").strip().lower() == "cookie"


def ensure_trusted_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin or not is_allowed_origin(origin):
        raise ForbiddenError("Request origin is not allowed.")


def read_refresh_cookie(request: Request) -> str | None:
    return request.cookies.get(settings.AUTH_COOKIE_NAME) or None


def is_persistent_session(request: Request) -> bool:
    return request.cookies.get(settings.AUTH_COOKIE_NAME + _SESSION_COOKIE_SUFFIX) == "1"


def set_refresh_cookie(response: Response, refresh_token: str, *, persistent: bool) -> None:
    max_age = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86_400 if persistent else None
    common = {
        "path": settings.AUTH_COOKIE_PATH,
        "secure": settings.AUTH_COOKIE_SECURE,
        "samesite": settings.AUTH_COOKIE_SAMESITE,
        "httponly": True,
        "max_age": max_age,
    }
    response.set_cookie(settings.AUTH_COOKIE_NAME, refresh_token, **common)
    response.set_cookie(settings.AUTH_COOKIE_NAME + _SESSION_COOKIE_SUFFIX, "1" if persistent else "0", **common)


def clear_refresh_cookie(response: Response) -> None:
    for name in (settings.AUTH_COOKIE_NAME, settings.AUTH_COOKIE_NAME + _SESSION_COOKIE_SUFFIX):
        response.delete_cookie(
            name,
            path=settings.AUTH_COOKIE_PATH,
            secure=settings.AUTH_COOKIE_SECURE,
            samesite=settings.AUTH_COOKIE_SAMESITE,
            httponly=True,
        )
