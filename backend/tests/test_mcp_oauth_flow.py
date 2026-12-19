"""
The MCP OAuth authorization server end to end, through the real ASGI app: dynamic registration, /authorize with PKCE and
an RFC 8707 resource, the consent API in the Volta app, /token, a real `/mcp` call with the issued token, refresh-token
rotation and reuse detection, and disconnecting from the app. Users and homes are created through the normal REST API.
"""
from __future__ import annotations

import uuid

import jwt
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.core.config import settings
from app.core.metrics import MCP_OAUTH_AUTHORIZATIONS, MCP_OAUTH_REFRESH_REUSE
from app.mcp_server.auth import get_revocation_store, mint_token
from app.mcp_server.oauth.deps import reset_oauth_singletons
from app.mcp_server.oauth.models import McpOAuthClient, McpOAuthRefreshToken
from app.mcp_server.oauth.mount import mount_mcp_oauth
from app.mcp_server.oauth.state import MemoryOAuthStateStore, RedisOAuthStateStore
from tests.assistant_helpers import auth_headers
from tests.mcp_oauth_helpers import (
    BASE,
    FRONTEND,
    LOOPBACK_REDIRECT,
    RESOURCE,
    FakeClock,
    build_harness,
    configure_settings,
    pkce_pair,
    query_of,
)
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.redis_helpers import fresh_provider, needs_redis

READ = ["energy:read", "knowledge:read"]


@pytest.fixture
def oauth_settings(monkeypatch):
    configure_settings(monkeypatch)
    get_revocation_store.cache_clear()
    reset_oauth_singletons()
    yield settings
    get_revocation_store.cache_clear()
    reset_oauth_singletons()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def harness(oauth_settings, client, db_session, clock):  # `client` resets the rate limiter and serves signup
    return build_harness(db_session, MemoryOAuthStateStore(clock=clock), clock)


async def _home(client, email: str) -> tuple[dict[str, str], str, uuid.UUID]:
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(client, headers)
    me = await client.get("/auth/me", headers=headers)
    return headers, household_id, uuid.UUID(me.json()["id"])


def _claims(access_token: str) -> dict:
    return jwt.decode(access_token, options={"verify_signature": False})


def _counter(metric, **labels) -> float:
    return (metric.labels(**labels) if labels else metric)._value.get()


# --- the whole flow ---------------------------------------------------------------------------------------------------


async def test_sign_in_flow_issues_tokens_that_work_on_mcp_and_refresh_rotates(client, harness):
    async with harness.serving():
        headers, household_id, user_id = await _home(client, "oauth-flow@example.com")

        metadata = (await harness.request("GET", "/.well-known/oauth-authorization-server")).json()
        assert metadata["issuer"] == BASE
        assert metadata["authorization_endpoint"] == f"{BASE}/authorize"
        assert metadata["registration_endpoint"] == f"{BASE}/register"
        assert metadata["revocation_endpoint"] == f"{BASE}/revoke"
        assert metadata["code_challenge_methods_supported"] == ["S256"]
        assert metadata["authorization_response_iss_parameter_supported"] is True

        registered_client, request_id, verifier = await harness.start()
        assert registered_client["scope"] == "energy:read knowledge:read actions:propose"
        assert "client_secret" not in registered_client  # a public client

        consent = await harness.consent(headers, request_id)
        assert consent.status_code == 200, consent.text
        assert consent.headers["cache-control"] == "no-store"
        body = consent.json()
        assert body["client"] == {
            "client_id": registered_client["client_id"],
            "client_name": "Claude",
            "client_uri": None,
            "redirect_host": "127.0.0.1:33418",
            "verified": False,
        }
        assert body["requested_scopes"] == ["energy:read", "knowledge:read", "actions:propose"]
        by_scope = {s["scope"]: s for s in body["scopes"]}
        assert by_scope["energy:read"]["label"] == "Read your energy data" and by_scope["energy:read"]["default_selected"]
        assert by_scope["actions:propose"]["sensitive"] and not by_scope["actions:propose"]["default_selected"]
        assert [h["household_id"] for h in body["homes"]] == [household_id]
        assert body["homes"][0]["is_primary"] is True and body["homes"][0]["label"]
        assert body["expires_at"]

        before = _counter(MCP_OAUTH_AUTHORIZATIONS, decision="approved")
        approved = await harness.approve(headers, request_id, household_id, READ)
        assert approved.status_code == 200, approved.text
        assert approved.headers["cache-control"] == "no-store"
        redirect = approved.json()["redirect_to"]
        assert redirect.startswith(LOOPBACK_REDIRECT + "?")
        params = query_of(redirect)
        assert params["state"] == "st-123" and params["iss"] == metadata["issuer"] and params["code"]
        assert _counter(MCP_OAUTH_AUTHORIZATIONS, decision="approved") == before + 1

        issued = await harness.exchange(registered_client, params["code"], verifier)
        assert issued.status_code == 200, issued.text
        assert issued.headers["cache-control"] == "no-store"
        tokens = issued.json()
        assert tokens["token_type"] == "Bearer" and tokens["expires_in"] == 900
        assert tokens["scope"] == "energy:read knowledge:read"
        assert tokens["refresh_token"].startswith("vmr_")
        claims = _claims(tokens["access_token"])
        assert claims["cid"] == registered_client["client_id"] and claims["cnm"] == "Claude"
        assert claims["hid"] == household_id and claims["sub"] == str(user_id) and claims["gid"]
        assert claims["exp"] - claims["iat"] == 900 and claims["aud"] == settings.MCP_TOKEN_AUDIENCE

        listed = await harness.list_tools(tokens["access_token"])
        assert listed.status_code == 200, listed.text
        assert "get_live_energy_state" in {tool["name"] for tool in listed.json()["result"]["tools"]}

        connections = await harness.request("GET", "/integrations/mcp/connections", headers=headers)
        [connection] = connections.json()
        assert connection["grant_id"] == claims["gid"] and connection["client_name"] == "Claude"
        assert connection["household_id"] == household_id and connection["scopes"] == READ
        assert connection["expires_at"] and connection["home_label"] and connection["created_at"]

        rotated = await harness.refresh(registered_client, tokens["refresh_token"])
        assert rotated.status_code == 200, rotated.text
        fresh = rotated.json()
        assert fresh["refresh_token"] != tokens["refresh_token"] and fresh["refresh_token"].startswith("vmr_")
        assert _claims(fresh["access_token"])["gid"] == claims["gid"]
        assert (await harness.list_tools(fresh["access_token"])).status_code == 200


async def test_reusing_a_rotated_refresh_token_revokes_the_whole_connection(client, harness, db_session):
    async with harness.serving():
        headers, household_id, _ = await _home(client, "oauth-reuse@example.com")
        oauth_client, code, verifier = await harness.code_for(headers, household_id, READ)
        first = (await harness.exchange(oauth_client, code, verifier)).json()
        second = (await harness.refresh(oauth_client, first["refresh_token"])).json()
        assert (await harness.list_tools(second["access_token"])).status_code == 200

        before = _counter(MCP_OAUTH_REFRESH_REUSE)
        replay = await harness.refresh(oauth_client, first["refresh_token"])
        assert replay.status_code == 400 and replay.json()["error"] == "invalid_grant"
        assert _counter(MCP_OAUTH_REFRESH_REUSE) == before + 1

        # The legitimate holder's newer tokens die with the grant, at once.
        assert (await harness.refresh(oauth_client, second["refresh_token"])).json()["error"] == "invalid_grant"
        assert (await harness.list_tools(second["access_token"])).status_code == 401
        rows = (await db_session.scalars(select(McpOAuthRefreshToken))).all()
        assert rows and all(row.revoked_at is not None for row in rows)
        assert (await harness.request("GET", "/integrations/mcp/connections", headers=headers)).json() == []


async def test_disconnecting_in_the_app_stops_a_live_access_token_immediately(client, harness):
    async with harness.serving():
        headers, household_id, _ = await _home(client, "oauth-disconnect@example.com")
        oauth_client, code, verifier = await harness.code_for(headers, household_id, READ)
        tokens = (await harness.exchange(oauth_client, code, verifier)).json()
        assert (await harness.list_tools(tokens["access_token"])).status_code == 200
        grant_id = _claims(tokens["access_token"])["gid"]

        deleted = await harness.request("DELETE", f"/integrations/mcp/connections/{grant_id}", headers=headers)
        assert deleted.status_code == 204, deleted.text

        assert (await harness.list_tools(tokens["access_token"])).status_code == 401  # well before its 15 minutes
        assert (await harness.refresh(oauth_client, tokens["refresh_token"])).json()["error"] == "invalid_grant"
        assert (await harness.request("GET", "/integrations/mcp/connections", headers=headers)).json() == []
        again = await harness.request("DELETE", f"/integrations/mcp/connections/{grant_id}", headers=headers)
        assert again.status_code == 404 and again.json()["error"]["code"] == "mcp_connection_not_found"


async def test_another_users_connection_cannot_be_deleted(client, harness):
    async with harness.serving():
        headers, household_id, _ = await _home(client, "oauth-owner@example.com")
        intruder, _, _ = await _home(client, "oauth-intruder@example.com")
        oauth_client, code, verifier = await harness.code_for(headers, household_id, READ)
        tokens = (await harness.exchange(oauth_client, code, verifier)).json()
        grant_id = _claims(tokens["access_token"])["gid"]

        refused = await harness.request("DELETE", f"/integrations/mcp/connections/{grant_id}", headers=intruder)
        assert refused.status_code == 404
        assert (await harness.list_tools(tokens["access_token"])).status_code == 200
        assert (await harness.request("GET", "/integrations/mcp/connections", headers=intruder)).json() == []


async def test_confidential_client_must_present_its_derived_secret(client, harness, db_session):
    headers, household_id, _ = await _home(client, "oauth-secret@example.com")
    oauth_client, code, verifier = await harness.code_for(
        headers, household_id, READ, client={"token_endpoint_auth_method": "client_secret_post"}
    )
    assert len(oauth_client["client_secret"]) == 64

    without = await harness.exchange({**oauth_client, "client_secret": None}, code, verifier)
    assert without.status_code == 401 and without.json()["error"] == "invalid_client"
    wrong = await harness.exchange({**oauth_client, "client_secret": "0" * 64}, code, verifier)
    assert wrong.status_code == 401 and wrong.json()["error"] == "invalid_client"
    row = await db_session.get(McpOAuthClient, oauth_client["client_id"])
    assert oauth_client["client_secret"] not in repr({c: getattr(row, c) for c in McpOAuthClient.__table__.columns.keys()})

    # Client authentication runs before the code is read, so the failed attempts did not spend it.
    assert (await harness.exchange(oauth_client, code, verifier)).status_code == 200


# --- negatives at the token endpoint ----------------------------------------------------------------------------------


async def test_wrong_pkce_verifier_is_refused_and_burns_the_code(client, harness):
    headers, household_id, _ = await _home(client, "oauth-pkce@example.com")
    oauth_client, code, verifier = await harness.code_for(headers, household_id, READ)

    wrong = await harness.exchange(oauth_client, code, pkce_pair()[0])
    assert wrong.status_code == 400 and wrong.json()["error"] == "invalid_grant"
    retry = await harness.exchange(oauth_client, code, verifier)
    assert retry.status_code == 400 and retry.json()["error"] == "invalid_grant"


async def test_an_authorization_code_works_once(client, harness):
    headers, household_id, _ = await _home(client, "oauth-once@example.com")
    oauth_client, code, verifier = await harness.code_for(headers, household_id, READ)

    assert (await harness.exchange(oauth_client, code, verifier)).status_code == 200
    replay = await harness.exchange(oauth_client, code, verifier)
    assert replay.status_code == 400 and replay.json()["error"] == "invalid_grant"


async def test_an_expired_authorization_code_is_refused(client, harness, clock):
    headers, household_id, _ = await _home(client, "oauth-expired@example.com")
    oauth_client, code, verifier = await harness.code_for(headers, household_id, READ)

    clock.advance(settings.MCP_AUTH_CODE_TTL_SECONDS + 1)
    late = await harness.exchange(oauth_client, code, verifier)
    assert late.status_code == 400 and late.json()["error"] == "invalid_grant"


async def test_redirect_uri_must_match_at_the_token_endpoint(client, harness):
    headers, household_id, _ = await _home(client, "oauth-redirect@example.com")
    oauth_client, code, verifier = await harness.code_for(
        headers, household_id, READ, client={"redirect_uris": [LOOPBACK_REDIRECT, "http://127.0.0.1:9/other"]}
    )
    mismatch = await harness.exchange(oauth_client, code, verifier, redirect_uri="http://127.0.0.1:9/other")
    assert mismatch.status_code == 400 and mismatch.json()["error"] == "invalid_request"


async def test_a_code_cannot_be_redeemed_by_another_client(client, harness):
    headers, household_id, _ = await _home(client, "oauth-otherclient@example.com")
    _, code, verifier = await harness.code_for(headers, household_id, READ)
    other = (await harness.register(client_name="Other")).json()

    stolen = await harness.exchange(other, code, verifier)
    assert stolen.status_code == 400 and stolen.json()["error"] == "invalid_grant"


# --- negatives at registration and /authorize -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "redirect_uri",
    [
        "http://evil.example/callback",
        "javascript:alert(1)",
        "data:text/html,hi",
        "file:///etc/passwd",
        "https://user@evil.example/callback",
        "https://app.example/callback#frag",
        "myapp:/callback",
        "http://localhost.evil.example/callback",
    ],
)
async def test_disallowed_redirect_uris_are_rejected_at_registration(harness, redirect_uri):
    response = await harness.register(redirect_uris=[redirect_uri])
    assert response.status_code == 400, response.text
    assert response.json()["error"] in ("invalid_redirect_uri", "invalid_client_metadata")


@pytest.mark.parametrize(
    "redirect_uri",
    [
        "https://claude.ai/api/mcp/auth_callback",
        "http://localhost:6274/oauth/callback",
        "http://127.0.0.1:33418/callback",
        "http://[::1]:5000/callback",
        "cursor://anysphere.cursor-mcp/oauth/callback",
        "com.example.app:/oauth/callback",
    ],
)
async def test_allowed_redirect_uris_register(harness, redirect_uri):
    response = await harness.register(redirect_uris=[redirect_uri])
    assert response.status_code == 201, response.text


async def test_unregistered_redirect_uri_at_authorize_is_not_followed(harness):
    oauth_client = (await harness.register()).json()
    response = await harness.authorize(oauth_client["client_id"], pkce_pair()[1], redirect_uri="http://127.0.0.1:1/evil")
    assert response.status_code == 400  # answered directly, never redirected to the unregistered URI
    assert "location" not in response.headers


async def test_resource_must_be_this_mcp_server(harness):
    oauth_client = (await harness.register()).json()
    challenge = pkce_pair()[1]

    foreign = await harness.authorize(oauth_client["client_id"], challenge, resource="https://evil.example/mcp")
    assert foreign.status_code == 302
    assert foreign.headers["location"].startswith(LOOPBACK_REDIRECT)
    assert query_of(foreign.headers["location"])["error"] == "invalid_target"

    for accepted in (None, RESOURCE + "/"):
        ok = await harness.authorize(oauth_client["client_id"], challenge, resource=accepted)
        assert ok.status_code == 302 and ok.headers["location"].startswith(f"{FRONTEND}/oauth/consent"), accepted


async def test_a_plain_pkce_challenge_is_refused(harness):
    oauth_client = (await harness.register()).json()
    response = await harness.authorize(oauth_client["client_id"], "short-plain-challenge")
    assert query_of(response.headers["location"])["error"] == "invalid_request"


async def test_scopes_beyond_the_clients_registration_are_refused(harness):
    unknown = await harness.register(scope="energy:read admin")
    assert unknown.status_code == 400

    read_only = (await harness.register(scope="energy:read")).json()
    assert read_only["scope"] == "energy:read"
    response = await harness.authorize(read_only["client_id"], pkce_pair()[1], scope="energy:read actions:propose")
    assert query_of(response.headers["location"])["error"] == "invalid_scope"


async def test_a_client_that_asks_for_nothing_gets_read_scopes_only(client, harness):
    headers, _, _ = await _home(client, "oauth-defaults@example.com")
    oauth_client = (await harness.register(scope=None)).json()
    assert oauth_client["scope"] == "energy:read knowledge:read actions:propose"  # may ask; the user decides

    response = await harness.authorize(oauth_client["client_id"], pkce_pair()[1], scope=None)
    request_id = query_of(response.headers["location"])["request"]
    assert (await harness.consent(headers, request_id)).json()["requested_scopes"] == READ


async def test_registration_is_rate_limited_per_ip(oauth_settings, client, db_session, clock, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_MCP_OAUTH", "2/minute")
    harness = build_harness(db_session, MemoryOAuthStateStore(clock=clock), clock)

    statuses = [(await harness.register()).status_code for _ in range(3)]
    assert statuses == [201, 201, 429]


# --- the consent API ----------------------------------------------------------------------------------------------------


async def test_approve_only_with_requested_scopes(client, harness):
    headers, household_id, _ = await _home(client, "oauth-scopes@example.com")
    _, request_id, _ = await harness.start(scope="energy:read")

    beyond = await harness.approve(headers, request_id, household_id, ["energy:read", "actions:propose"])
    assert beyond.status_code == 400 and beyond.json()["error"]["code"] == "invalid_scopes"
    empty = await harness.approve(headers, request_id, household_id, [])
    assert empty.status_code == 400
    assert (await harness.approve(headers, request_id, household_id, ["energy:read"])).status_code == 200


async def test_approve_for_another_users_home_is_404(client, harness):
    headers, _, _ = await _home(client, "oauth-home-a@example.com")
    _, other_home, _ = await _home(client, "oauth-home-b@example.com")
    _, request_id, _ = await harness.start()

    response = await harness.approve(headers, request_id, other_home, READ)
    assert response.status_code == 404 and response.json()["error"]["code"] == "home_not_found"


async def test_a_consent_request_belongs_to_the_first_user_who_opens_it(client, harness):
    owner, household_id, _ = await _home(client, "oauth-req-a@example.com")
    other, other_home, _ = await _home(client, "oauth-req-b@example.com")
    _, request_id, _ = await harness.start()

    assert (await harness.consent(owner, request_id)).status_code == 200
    assert (await harness.consent(other, request_id)).status_code == 404
    assert (await harness.approve(other, request_id, other_home, READ)).status_code == 404
    assert (await harness.deny(other, request_id)).status_code == 404
    assert (await harness.approve(owner, request_id, household_id, READ)).status_code == 200


async def test_deny_redirects_with_access_denied_and_the_request_is_spent(client, harness):
    headers, household_id, _ = await _home(client, "oauth-deny@example.com")
    _, request_id, _ = await harness.start()

    before = _counter(MCP_OAUTH_AUTHORIZATIONS, decision="denied")
    denied = await harness.deny(headers, request_id)
    assert denied.status_code == 200, denied.text
    params = query_of(denied.json()["redirect_to"])
    assert params["error"] == "access_denied" and params["state"] == "st-123" and params["iss"] == BASE
    assert "code" not in params
    assert _counter(MCP_OAUTH_AUTHORIZATIONS, decision="denied") == before + 1

    approve_after = await harness.approve(headers, request_id, household_id, READ)
    assert approve_after.status_code == 409 and approve_after.json()["error"]["code"] == "oauth_request_already_decided"
    assert (await harness.consent(headers, request_id)).status_code == 409


async def test_unknown_or_expired_requests_are_404(client, harness, clock):
    headers, _, _ = await _home(client, "oauth-unknown@example.com")
    assert (await harness.consent(headers, "A" * 22)).status_code == 404
    assert (await harness.consent(headers, "not-an-id")).status_code == 404

    _, request_id, _ = await harness.start()
    clock.advance(settings.MCP_AUTH_REQUEST_TTL_SECONDS + 1)
    assert (await harness.consent(headers, request_id)).status_code == 404


async def test_the_consent_api_requires_a_volta_login(harness):
    _, request_id, _ = await harness.start()
    assert (await harness.request("GET", f"/integrations/mcp/oauth/requests/{request_id}")).status_code == 401
    assert (await harness.request("GET", "/integrations/mcp/connections")).status_code == 401


# --- revocation endpoint, developer tokens, wiring ----------------------------------------------------------------------


async def test_revoke_endpoint_ends_the_grant_for_a_refresh_token_and_denies_an_access_token(client, harness):
    async with harness.serving():
        headers, household_id, _ = await _home(client, "oauth-revoke@example.com")
        oauth_client, code, verifier = await harness.code_for(headers, household_id, READ)
        tokens = (await harness.exchange(oauth_client, code, verifier)).json()
        client_id = oauth_client["client_id"]

        revoked = await harness.request("POST", "/revoke", data={"token": tokens["access_token"], "client_id": client_id})
        assert revoked.status_code == 200
        assert (await harness.list_tools(tokens["access_token"])).status_code == 401
        refreshed = (await harness.refresh(oauth_client, tokens["refresh_token"])).json()  # the grant lives on
        assert (await harness.list_tools(refreshed["access_token"])).status_code == 200

        form = {"token": refreshed["refresh_token"], "token_type_hint": "refresh_token", "client_id": client_id}
        assert (await harness.request("POST", "/revoke", data=form)).status_code == 200
        assert (await harness.list_tools(refreshed["access_token"])).status_code == 401
        assert (await harness.refresh(oauth_client, refreshed["refresh_token"])).json()["error"] == "invalid_grant"


async def test_hand_minted_developer_tokens_still_work(client, harness):
    async with harness.serving():
        _, household_id, user_id = await _home(client, "oauth-dev@example.com")
        token = mint_token(user_id=user_id, household_id=household_id, client_id="dev", scopes=READ, ttl_minutes=5).token
        assert "gid" not in _claims(token)
        assert (await harness.list_tools(token)).status_code == 200


async def test_oauth_routes_are_not_mounted_when_switched_off(oauth_settings, monkeypatch, client):
    monkeypatch.setattr(settings, "MCP_OAUTH_ENABLED", False)
    assert mount_mcp_oauth(FastAPI(), settings) is None
    monkeypatch.setattr(settings, "MCP_OAUTH_ENABLED", True)
    monkeypatch.setattr(settings, "MCP_ENABLED", False)
    assert mount_mcp_oauth(FastAPI(), settings) is None
    for path in ("/.well-known/oauth-authorization-server", "/authorize", "/integrations/mcp/connections"):
        assert (await client.get(path)).status_code == 404, path  # main.app was imported with MCP off


def test_production_requires_an_https_issuer(oauth_settings, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="https"):
        mount_mcp_oauth(FastAPI(), settings)


# --- Redis-backed state -------------------------------------------------------------------------------------------------


@needs_redis
async def test_flow_with_the_redis_state_store(oauth_settings, client, db_session, clock):
    async with fresh_provider() as provider:
        harness = build_harness(db_session, RedisOAuthStateStore(provider, clock=clock), clock)
        async with harness.serving():
            headers, household_id, _ = await _home(client, "oauth-redis@example.com")
            other, _, _ = await _home(client, "oauth-redis-2@example.com")
            oauth_client, request_id, verifier = await harness.start()

            assert (await harness.consent(headers, request_id)).status_code == 200
            assert (await harness.consent(other, request_id)).status_code == 404
            approved = await harness.approve(headers, request_id, household_id, READ)
            code = query_of(approved.json()["redirect_to"])["code"]
            assert (await harness.approve(headers, request_id, household_id, READ)).status_code == 409

            tokens = await harness.exchange(oauth_client, code, verifier)
            assert tokens.status_code == 200, tokens.text
            assert (await harness.exchange(oauth_client, code, verifier)).json()["error"] == "invalid_grant"
            assert (await harness.list_tools(tokens.json()["access_token"])).status_code == 200
