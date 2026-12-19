"""
Mounting the OAuth authorization server into the FastAPI app (when MCP_ENABLED and MCP_OAUTH_ENABLED).

The SDK's routes (`create_auth_routes`) go at the ORIGIN root, where clients look for them after reading the
protected-resource metadata (which names MCP_ISSUER_URL as the authorization server):

  GET  /.well-known/oauth-authorization-server   RFC 8414 metadata (also advertises RFC 9207 `iss`)
  GET  /authorize                                 parks the request, redirects the browser to the consent page
  POST /token                                     authorization_code (PKCE) and refresh_token grants
  POST /register                                  RFC 7591 dynamic client registration
  POST /revoke                                    RFC 7009 revocation

/register, /token and /authorize are rate limited per IP (`RATE_LIMIT_MCP_OAUTH`). The app-facing consent and
connections API (`app_router.py`) is included under /integrations/mcp.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import FastAPI
from mcp.server.auth.handlers.metadata import MetadataHandler
from mcp.server.auth.routes import (
    AUTHORIZATION_PATH,
    REGISTRATION_PATH,
    TOKEN_PATH,
    build_metadata,
    cors_middleware,
    create_auth_routes,
)
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from starlette.routing import BaseRoute, Route

from app.agents_platform.api.deps import get_db_scope
from app.core.config import Settings
from app.core.rate_limit import limiter
from app.mcp_server.auth import VoltaTokenVerifier, get_revocation_store
from app.mcp_server.contracts import ALL_SCOPES
from app.mcp_server.oauth.app_router import router as app_router
from app.mcp_server.oauth.credentials import KeyedHasher
from app.mcp_server.oauth.deps import get_oauth_config, get_oauth_state_store
from app.mcp_server.oauth.provider import SessionScope, VoltaOAuthProvider
from app.mcp_server.oauth.rate_limit import PerIpRateLimit, client_ip_var
from app.mcp_server.oauth.scopes import ordered
from app.mcp_server.oauth.state import OAuthStateStore

logger = logging.getLogger("volta.mcp.oauth")

METADATA_PATH = "/.well-known/oauth-authorization-server"
RATE_LIMITED_PATHS = frozenset({AUTHORIZATION_PATH, TOKEN_PATH, REGISTRATION_PATH})


@dataclass(frozen=True)
class OAuthMount:
    provider: VoltaOAuthProvider
    routes: tuple[BaseRoute, ...]


def mount_mcp_oauth(
    app: FastAPI,
    settings: Settings,
    *,
    session_scope: SessionScope | None = None,
    state: OAuthStateStore | None = None,
    clock: Callable[[], float] = time.time,
) -> OAuthMount | None:
    """Mount the authorization server; None when it is switched off. `session_scope`, `state` and `clock` exist for
    tests (a test that passes `state` must also override `get_oauth_state_store` for the app API).

    By default the state store, the revocation store and the config are the process-wide instances from `deps` and
    `auth`, so the SDK routes and the app API share them."""
    if not (settings.MCP_ENABLED and settings.MCP_OAUTH_ENABLED):
        return None
    production = settings.ENVIRONMENT.lower() == "production"
    if production and not settings.MCP_ISSUER_URL.startswith("https://"):
        raise RuntimeError("MCP_ISSUER_URL must be an https URL when ENVIRONMENT=production and MCP_OAUTH_ENABLED=true")

    scope = session_scope or get_db_scope()
    revocations = get_revocation_store()
    provider = VoltaOAuthProvider(
        session_scope=scope,
        state=state if state is not None else get_oauth_state_store(),
        revocations=revocations,
        verifier=VoltaTokenVerifier(session_factory=scope, revocations=revocations, fail_closed=production),
        config=get_oauth_config(),
        hasher=KeyedHasher(settings.JWT_SECRET_KEY),
        clock=clock,
        client_ip=client_ip_var.get,
    )
    routes = tuple(build_auth_routes(provider, settings))
    app.router.routes.extend(routes)
    app.include_router(app_router)
    logger.info("mcp oauth authorization server mounted (issuer %s)", settings.MCP_ISSUER_URL)
    return OAuthMount(provider=provider, routes=routes)


def build_auth_routes(provider: VoltaOAuthProvider, settings: Settings) -> list[BaseRoute]:
    """The SDK's routes with Volta's metadata, per-IP limits, and endpoint names SlowAPIMiddleware can read."""
    # AuthSettings keeps a path-less issuer without a trailing slash: RFC 8414/9207 compare issuers as exact strings,
    # and the `iss` the consent API puts in the redirect is this same value.
    issuer = AuthSettings(
        issuer_url=settings.MCP_ISSUER_URL, resource_server_url=settings.MCP_PUBLIC_URL, validate_token_resource=True
    ).issuer_url
    # A client that registers without `scope` may later ask for any Volta scope: least privilege is applied when it asks
    # (read scopes when /authorize names none) and on the consent page (actions:propose is opt-in, off by default).
    # Defaulting registrations to read-only would make every later request for actions:propose fail with invalid_scope.
    registration = ClientRegistrationOptions(
        enabled=True, valid_scopes=sorted(ALL_SCOPES), default_scopes=ordered(ALL_SCOPES)
    )
    revocation = RevocationOptions(enabled=True)
    routes: list[BaseRoute] = [_metadata_route(issuer, registration, revocation)]
    for route in create_auth_routes(
        provider, issuer, client_registration_options=registration, revocation_options=revocation
    ):
        if not isinstance(route, Route) or route.path == METADATA_PATH:
            continue
        routes.append(_rate_limited(route, settings) if route.path in RATE_LIMITED_PATHS else _named_route(route))
    return routes


def _metadata_route(issuer, registration: ClientRegistrationOptions, revocation: RevocationOptions) -> Route:
    metadata = build_metadata(issuer, None, registration, revocation)
    metadata.authorization_response_iss_parameter_supported = True  # the consent API always adds `iss`
    endpoint = cors_middleware(MetadataHandler(metadata).handle, ["GET", "OPTIONS"])
    return Route(METADATA_PATH, endpoint=_named(endpoint, "mcp_oauth_metadata"), methods=["GET", "OPTIONS"])


def _rate_limited(route: Route, settings: Settings) -> Route:
    name = f"mcp_oauth{route.path.replace('/', '_')}"
    wrapped = PerIpRateLimit(route.endpoint, limiter=limiter, limit=settings.RATE_LIMIT_MCP_OAUTH, endpoint=route.path)
    return Route(route.path, endpoint=_named(wrapped, name), methods=sorted(route.methods or ()))


def _named_route(route: Route) -> Route:
    _named(route.endpoint, f"mcp_oauth{route.path.replace('/', '_')}")
    return route


def _named(endpoint: object, name: str) -> object:
    """SlowAPIMiddleware (on main.app) reads `__name__`/`__module__` of every matched endpoint; ASGI objects have none
    (same fix as `server._named`)."""
    setattr(endpoint, "__name__", name)
    setattr(endpoint, "__module__", __name__)
    return endpoint
