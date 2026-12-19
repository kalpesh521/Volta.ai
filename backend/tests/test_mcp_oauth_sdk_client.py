"""
Interoperability: the official MCP SDK's own OAuth client (`OAuthClientProvider`, what MCP apps embed) signs in to Volta
end to end and calls a tool. It discovers everything itself from the 401: RFC 9728 protected-resource metadata, RFC 8414
authorization-server metadata, dynamic client registration, PKCE, the RFC 8707 resource and the RFC 9207 `iss` check.
Only the person's part (the consent page) is played by the test, through the app's consent API.
"""
from __future__ import annotations

import json
import uuid

import httpx2
import pytest
from mcp import Client
from mcp.client.auth import OAuthClientProvider, TokenStorage
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

from app.core.config import settings
from app.mcp_server.auth import get_revocation_store
from app.mcp_server.oauth.deps import reset_oauth_singletons
from app.mcp_server.oauth.state import MemoryOAuthStateStore
from tests.assistant_helpers import auth_headers
from tests.mcp_oauth_helpers import BASE, FRONTEND, LOOPBACK_REDIRECT, RESOURCE, FakeClock, build_harness, configure_settings, query_of
from tests.onboarding_helpers import complete_hybrid_onboarding


class InMemoryTokenStorage(TokenStorage):
    def __init__(self) -> None:
        self.tokens: OAuthToken | None = None
        self.client_info: OAuthClientInformationFull | None = None

    async def get_tokens(self) -> OAuthToken | None:
        return self.tokens

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self.tokens = tokens

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self.client_info

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self.client_info = client_info


@pytest.fixture
def oauth_settings(monkeypatch):
    configure_settings(monkeypatch)
    get_revocation_store.cache_clear()
    reset_oauth_singletons()
    yield settings
    get_revocation_store.cache_clear()
    reset_oauth_singletons()


@pytest.fixture
def harness(oauth_settings, client, db_session):
    clock = FakeClock()
    return build_harness(db_session, MemoryOAuthStateStore(clock=clock), clock)


async def test_the_sdk_oauth_client_signs_in_and_calls_a_tool(client, harness):
    async with harness.serving():
        headers = await auth_headers(client, f"sdk-client-{uuid.uuid4().hex[:6]}@example.com")
        household_id = await complete_hybrid_onboarding(client, headers)
        seen: dict[str, str] = {}

        async def redirect_handler(authorize_url: str) -> None:
            """The browser: follow /authorize to the consent page, then allow access to one home, read-only."""
            sent_to_consent = await harness.request("GET", authorize_url.removeprefix(BASE))
            assert sent_to_consent.status_code == 302, sent_to_consent.text
            location = sent_to_consent.headers["location"]
            assert location.startswith(f"{FRONTEND}/oauth/consent?request="), location
            request_id = query_of(location)["request"]
            approved = await harness.approve(headers, request_id, household_id, ["energy:read"])
            assert approved.status_code == 200, approved.text
            seen["redirect_to"] = approved.json()["redirect_to"]

        async def callback_handler() -> AuthorizationCodeResult:
            params = query_of(seen["redirect_to"])
            return AuthorizationCodeResult(code=params["code"], state=params.get("state"), iss=params.get("iss"))

        storage = InMemoryTokenStorage()
        provider = OAuthClientProvider(
            server_url=RESOURCE,
            client_metadata=OAuthClientMetadata(
                client_name="SDK interop client",
                redirect_uris=[LOOPBACK_REDIRECT],
                grant_types=["authorization_code", "refresh_token"],
                response_types=["code"],
                token_endpoint_auth_method="none",
            ),
            storage=storage,
            redirect_handler=redirect_handler,
            callback_handler=callback_handler,
        )
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=harness.app), base_url=BASE, auth=provider)

        async with Client(streamable_http_client(f"{BASE}/mcp/", http_client=http)) as session:
            tools = await session.list_tools()
            result = await session.call_tool("get_household_profile", {})

        assert seen["redirect_to"].startswith(LOOPBACK_REDIRECT)
        assert storage.client_info is not None and storage.client_info.client_id
        assert storage.tokens is not None and storage.tokens.refresh_token
        assert storage.tokens.expires_in is not None and storage.tokens.expires_in <= settings.MCP_ACCESS_TOKEN_TTL_SECONDS
        assert "get_household_profile" in {tool.name for tool in tools.tools}
        assert not result.is_error, result.content
        assert json.loads(result.content[0].text)["trust"] == "trusted"
