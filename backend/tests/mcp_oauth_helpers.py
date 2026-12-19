"""
Shared harness for the MCP OAuth tests: a dedicated FastAPI app with `/mcp` and the OAuth server mounted on the test
database, a controllable clock, and small helpers that drive the real HTTP endpoints like an MCP client would.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI
from slowapi.middleware import SlowAPIMiddleware

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import register_exception_handlers
from app.core.rate_limit import limiter
from app.mcp_server.oauth.deps import get_oauth_clock, get_oauth_state_store
from app.mcp_server.oauth.mount import OAuthMount, mount_mcp_oauth
from app.mcp_server.oauth.state import OAuthStateStore
from app.mcp_server.server import McpMount, mount_mcp

BASE = "http://localhost:8000"
RESOURCE = f"{BASE}/mcp"
FRONTEND = "http://localhost:5173"
LOOPBACK_REDIRECT = "http://127.0.0.1:33418/callback"
ALL_SCOPE = "energy:read knowledge:read actions:propose"
JSONRPC_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
# Protocol 2026-07-28 is stateless: every request carries its protocol version and capabilities in params._meta.
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}}


class FakeClock:
    """Epoch seconds that start at the real time and move only when a test says so."""

    def __init__(self) -> None:
        self.now = time.time()

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def query_of(url: str) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


@dataclass
class OAuthHarness:
    app: FastAPI
    mcp: McpMount
    oauth: OAuthMount
    clock: FakeClock
    state: OAuthStateStore
    _http: list[httpx.AsyncClient] = field(default_factory=list)

    @asynccontextmanager
    async def serving(self):
        """Run the MCP SDK's session manager around a test body (it must be entered in the test's own task)."""
        async with self.mcp.lifespan():
            yield self

    async def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=BASE) as http:
            return await http.request(method, path, follow_redirects=False, **kwargs)

    async def register(self, **metadata: Any) -> httpx.Response:
        body = {"client_name": "Claude", "redirect_uris": [LOOPBACK_REDIRECT], "token_endpoint_auth_method": "none"}
        body.update(metadata)
        return await self.request("POST", "/register", json=body)

    async def authorize(self, client_id: str, challenge: str, **params: Any) -> httpx.Response:
        query = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": LOOPBACK_REDIRECT,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "st-123",
            "scope": ALL_SCOPE,
            "resource": RESOURCE,
        }
        query.update(params)
        return await self.request("GET", "/authorize", params={k: v for k, v in query.items() if v is not None})

    async def consent(self, headers: dict[str, str], request_id: str) -> httpx.Response:
        return await self.request("GET", f"/integrations/mcp/oauth/requests/{request_id}", headers=headers)

    async def approve(self, headers: dict[str, str], request_id: str, household_id: str, scopes: list[str]) -> httpx.Response:
        return await self.request(
            "POST",
            f"/integrations/mcp/oauth/requests/{request_id}/approve",
            json={"household_id": household_id, "scopes": scopes},
            headers=headers,
        )

    async def deny(self, headers: dict[str, str], request_id: str) -> httpx.Response:
        return await self.request("POST", f"/integrations/mcp/oauth/requests/{request_id}/deny", headers=headers)

    async def token(self, **form: str) -> httpx.Response:
        return await self.request("POST", "/token", data=form)

    async def list_tools(self, access_token: str) -> httpx.Response:
        return await self.request(
            "POST", "/mcp/", json=LIST_TOOLS, headers={**JSONRPC_HEADERS, "Authorization": f"Bearer {access_token}"}
        )

    async def start(self, *, scope: str = ALL_SCOPE, client: dict[str, Any] | None = None) -> tuple[dict, str, str]:
        """Register a public client and send it through /authorize. Returns (client, request_id, code_verifier)."""
        registered = await self.register(**(client or {}))
        assert registered.status_code == 201, registered.text
        verifier, challenge = pkce_pair()
        response = await self.authorize(registered.json()["client_id"], challenge, scope=scope)
        assert response.status_code == 302, response.text
        location = response.headers["location"]
        assert location.startswith(f"{FRONTEND}/oauth/consent?request="), location
        return registered.json(), query_of(location)["request"], verifier

    async def code_for(self, headers: dict[str, str], household_id: str, scopes: list[str], **start: Any) -> tuple[dict, str, str]:
        """Run the browser part of the flow. Returns (client, code, code_verifier)."""
        client, request_id, verifier = await self.start(**start)
        approved = await self.approve(headers, request_id, household_id, scopes)
        assert approved.status_code == 200, approved.text
        return client, query_of(approved.json()["redirect_to"])["code"], verifier

    async def exchange(self, client: dict, code: str, verifier: str, **extra: str) -> httpx.Response:
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": LOOPBACK_REDIRECT,
            "client_id": client["client_id"],
            "code_verifier": verifier,
            "resource": RESOURCE,
        }
        if client.get("client_secret"):
            form["client_secret"] = client["client_secret"]
        form.update(extra)
        return await self.token(**form)

    async def refresh(self, client: dict, refresh_token: str) -> httpx.Response:
        form = {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client["client_id"]}
        if client.get("client_secret"):
            form["client_secret"] = client["client_secret"]
        return await self.token(**form)


def configure_settings(monkeypatch) -> None:
    monkeypatch.setattr(settings, "MCP_ENABLED", True)
    monkeypatch.setattr(settings, "MCP_OAUTH_ENABLED", True)
    monkeypatch.setattr(settings, "MCP_STORE", "memory")
    monkeypatch.setattr(settings, "MCP_PUBLIC_URL", RESOURCE)
    monkeypatch.setattr(settings, "MCP_ISSUER_URL", BASE)
    monkeypatch.setattr(settings, "FRONTEND_URL", FRONTEND)


def build_harness(db_session, state: OAuthStateStore, clock: FakeClock) -> OAuthHarness:
    @asynccontextmanager
    async def scope():
        yield db_session
        await db_session.flush()

    async def test_db():
        yield db_session

    app = FastAPI()
    app.state.limiter = limiter
    app.add_middleware(SlowAPIMiddleware)  # as on main.app: it reads every matched endpoint's __name__
    register_exception_handlers(app)
    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_oauth_state_store] = lambda: state
    app.dependency_overrides[get_oauth_clock] = lambda: clock
    mcp = mount_mcp(app, settings, session_scope=scope)
    oauth = mount_mcp_oauth(app, settings, session_scope=scope, state=state, clock=clock)
    assert mcp is not None and oauth is not None
    return OAuthHarness(app=app, mcp=mcp, oauth=oauth, clock=clock, state=state)
