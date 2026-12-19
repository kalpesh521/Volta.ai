"""
Building blocks of the MCP OAuth server, each on its own: the redirect URI policy, the state stores (memory always, Redis
when TEST_REDIS_URL is set), grant revocation in the deny-list and in the verifier, OAuth claims on the `Principal`,
refresh-token rotation races, the connections list and the maintenance sweep.
"""
from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest
from mcp.server.auth.provider import TokenError
from mcp.shared.auth import OAuthClientInformationFull
from sqlalchemy import func, select

from app.core.config import settings
from app.mcp_server.auth import (
    MemoryRevocationStore,
    RedisRevocationStore,
    VoltaTokenVerifier,
    display_client_name,
    mint_grant_token,
    principal_from_access_token,
)
from app.mcp_server.contracts import ALL_SCOPES
from app.mcp_server.oauth.config import OAuthConfig
from app.mcp_server.oauth.consent import ConsentService
from app.mcp_server.oauth.credentials import KeyedHasher, new_refresh_token, sha256_hex
from app.mcp_server.oauth.grants import GrantService
from app.mcp_server.oauth.maintenance import sweep
from app.mcp_server.oauth.models import McpOAuthClient, McpOAuthGrant, McpOAuthRefreshToken
from app.mcp_server.oauth.provider import VoltaOAuthProvider
from app.mcp_server.oauth.redirects import RedirectUriRejected, redirect_display_host, validate_redirect_uri
from app.mcp_server.oauth.repository import OAuthRepository
from app.mcp_server.oauth.scopes import SCOPE_CATALOGUE
from app.mcp_server.oauth.state import IssuedCode, MemoryOAuthStateStore, PendingAuthorization, RedisOAuthStateStore
from app.models.user import User
from tests.assistant_helpers import auth_headers
from tests.mcp_oauth_helpers import FakeClock
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.redis_helpers import REDIS_URL, fresh_provider

READ = ("energy:read", "knowledge:read")
CONFIG = OAuthConfig(
    issuer_url="http://localhost:8000",
    resource_url="http://localhost:8000/mcp",
    frontend_url="http://localhost:5173",
    access_token_ttl_seconds=900,
    refresh_token_ttl_seconds=30 * 86_400,
    auth_code_ttl_seconds=60,
    auth_request_ttl_seconds=600,
    client_idle_seconds=30 * 86_400,
    jwt_leeway_seconds=settings.JWT_LEEWAY_SECONDS,
)
STORE_KINDS = ["memory", pytest.param("redis", marks=pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL is not set"))]


# --- pure policy --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "uri",
    [
        "https://claude.ai/api/mcp/auth_callback",
        "http://localhost/cb",
        "http://127.0.0.1:1/cb",
        "http://[::1]:65535/cb",
        "cursor://anysphere.cursor-mcp/oauth/callback",
        "com.example.app:/oauth",
        "vscode.dev:/redirect",
    ],
)
def test_redirect_policy_allows(uri):
    validate_redirect_uri(uri)


@pytest.mark.parametrize(
    "uri",
    [
        "http://example.com/cb",
        "http://10.0.0.1/cb",
        "http://localhost.evil.com/cb",
        "https:///nohost",
        "https://a:b@example.com/cb",
        "https://example.com/cb#x",
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,x",
        "file:///etc/passwd",
        "ws://localhost/cb",
        "javascript://example.com/%0aalert(1)",  # a dotted authority does not make a script scheme acceptable
        "file://fileserver.example/share/cb",
        "data://x.example/text",
        "myapp://callback",
        "",
        "https://example.com/" + "a" * 2000,
    ],
)
def test_redirect_policy_refuses(uri):
    with pytest.raises(RedirectUriRejected):
        validate_redirect_uri(uri)


def test_redirect_display_host_shows_where_the_code_goes():
    assert redirect_display_host("https://claude.ai/api/mcp/auth_callback") == "claude.ai"
    assert redirect_display_host("http://127.0.0.1:33418/cb") == "127.0.0.1:33418"
    assert redirect_display_host("cursor://anysphere.cursor-mcp/oauth/callback") == "cursor://anysphere.cursor-mcp"
    assert redirect_display_host("com.example.app:/oauth") == "com.example.app:"


def test_every_scope_has_consent_wording_and_only_reads_are_on_by_default():
    assert set(SCOPE_CATALOGUE) == ALL_SCOPES
    assert {s for s, info in SCOPE_CATALOGUE.items() if info.default_selected} == set(READ)
    assert {s for s, info in SCOPE_CATALOGUE.items() if info.sensitive} == {"actions:propose"}


def test_client_display_names_are_sanitised():
    assert display_client_name("  Claude\u202e  Desktop\x00 ") == "Claude Desktop"
    assert display_client_name("x" * 100) == "x" * 64
    assert display_client_name("\u200b\x07") is None
    assert display_client_name(None) is None


def test_derived_client_secrets_are_stable_per_client_and_key():
    hasher = KeyedHasher("key-1")
    assert hasher.client_secret("a") == hasher.client_secret("a") != hasher.client_secret("b")
    assert KeyedHasher("key-2").client_secret("a") != hasher.client_secret("a")
    assert hasher.ip_hash("1.2.3.4") != hasher.client_secret("1.2.3.4")  # separate labels


def test_grant_tokens_carry_gid_and_cnm_and_validate_inputs():
    user = uuid.uuid4()
    minted = mint_grant_token(
        user_id=user, household_id="home_1", client_id=str(uuid.uuid4()), client_name="Claude\x00",
        grant_id=uuid.uuid4().hex, scopes=READ, ttl_seconds=900,
    )
    assert (minted.expires_at - datetime.now(timezone.utc)).total_seconds() <= 900
    with pytest.raises(ValueError):
        mint_grant_token(user_id=user, household_id="h", client_id="c", client_name=None, grant_id="", scopes=READ, ttl_seconds=900)
    with pytest.raises(ValueError):
        mint_grant_token(user_id=user, household_id="h", client_id="c", client_name=None, grant_id="g", scopes=READ, ttl_seconds=0)
    with pytest.raises(ValueError):
        mint_grant_token(user_id=user, household_id="h", client_id="c", client_name=None, grant_id="g", scopes=["admin"], ttl_seconds=9)


def test_resource_matching_tolerates_a_trailing_slash_only():
    assert CONFIG.is_our_resource("http://localhost:8000/mcp/")
    assert not CONFIG.is_our_resource("http://localhost:8000/mcp2")
    assert CONFIG.consent_url("abc") == "http://localhost:5173/oauth/consent?request=abc"


# --- state stores -------------------------------------------------------------------------------------------------------


@asynccontextmanager
async def _state_store(kind: str, clock: FakeClock):
    if kind == "memory":
        yield MemoryOAuthStateStore(clock=clock)
        return
    async with fresh_provider() as provider:
        yield RedisOAuthStateStore(provider, clock=clock)


def _pending(request_id: str, clock: FakeClock) -> PendingAuthorization:
    return PendingAuthorization(
        request_id=request_id, client_id="c1", redirect_uri="http://127.0.0.1:1/cb", redirect_uri_provided_explicitly=True,
        code_challenge="x" * 43, scopes=READ, state="s", resource=CONFIG.resource_url, expires_at=clock() + 600,
    )


def _code(clock: FakeClock) -> IssuedCode:
    return IssuedCode(
        client_id="c1", redirect_uri="http://127.0.0.1:1/cb", redirect_uri_provided_explicitly=True, code_challenge="x" * 43,
        scopes=READ, resource=CONFIG.resource_url, user_id=str(uuid.uuid4()), household_id="home_1", expires_at=clock() + 60,
    )


@pytest.mark.parametrize("kind", STORE_KINDS)
async def test_a_consent_request_is_claimed_once_and_decided_once(kind):
    clock = FakeClock()
    async with _state_store(kind, clock) as store:
        request = _pending("r" * 22, clock)
        await store.save_request(request)
        assert await store.load_request(request.request_id) == request
        assert await store.claim_request(request.request_id, "alice")
        assert await store.claim_request(request.request_id, "alice")
        assert not await store.claim_request(request.request_id, "mallory")
        assert not await store.is_decided(request.request_id)

        assert await store.consume_request(request.request_id) == request
        assert await store.consume_request(request.request_id) is None
        assert await store.load_request(request.request_id) is None
        assert await store.is_decided(request.request_id)
        assert not await store.claim_request("u" * 22, "alice")  # unknown


@pytest.mark.parametrize("kind", STORE_KINDS)
async def test_an_authorization_code_can_be_taken_once(kind):
    clock = FakeClock()
    async with _state_store(kind, clock) as store:
        code = _code(clock)
        await store.save_code("h1", code)
        assert await store.take_code("h1") == code
        assert await store.take_code("h1") is None


@pytest.mark.parametrize("kind", STORE_KINDS)
async def test_state_expires_on_the_stores_clock(kind):
    clock = FakeClock()
    async with _state_store(kind, clock) as store:
        await store.save_request(_pending("e" * 22, clock))
        await store.save_code("h2", _code(clock))
        clock.advance(601)
        assert await store.load_request("e" * 22) is None
        assert await store.take_code("h2") is None


async def test_the_memory_state_store_is_bounded():
    clock = FakeClock()
    store = MemoryOAuthStateStore(clock=clock, max_entries=3)
    for i in range(5):
        await store.save_code(f"h{i}", _code(clock))
    assert len(store) == 3


# --- grant deny-list ----------------------------------------------------------------------------------------------------


async def test_memory_store_denies_a_grant_until_its_tokens_expire():
    clock = FakeClock()
    store = MemoryRevocationStore(clock=clock)
    await store.revoke_grant("g1", expires_at=clock() + 10)
    assert await store.is_grant_revoked("g1") and not await store.is_revoked("g1")  # separate namespaces
    clock.advance(11)
    assert not await store.is_grant_revoked("g1")


@pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL is not set")
async def test_redis_store_denies_a_grant():
    async with fresh_provider() as provider:
        store = RedisRevocationStore(provider)
        await store.revoke_grant("g1", expires_at=time.time() + 30)
        assert await store.is_grant_revoked("g1") and not await store.is_revoked("g1")
        assert not await store.is_grant_revoked("g2")


# --- verifier and principal ---------------------------------------------------------------------------------------------


async def _home(client, db_session, email: str) -> tuple[uuid.UUID, str]:
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(client, headers)
    user_id = (await db_session.execute(select(User.id).where(User.email == email))).scalar_one()
    return user_id, household_id


async def _grant(db_session, user_id: uuid.UUID, household_id: str, *, created_at: datetime | None = None) -> McpOAuthGrant:
    client = McpOAuthClient(
        client_id=str(uuid.uuid4()), client_name="Claude", redirect_uris=["http://127.0.0.1:1/cb"],
        grant_types=["authorization_code", "refresh_token"], scope="energy:read knowledge:read", token_endpoint_auth_method="none",
        created_at=created_at or datetime.now(timezone.utc),
    )
    db_session.add(client)
    await db_session.flush()
    grant = McpOAuthGrant(
        user_id=user_id, household_id=household_id, client_id=client.client_id, scopes="energy:read knowledge:read",
        created_at=created_at or datetime.now(timezone.utc),
    )
    db_session.add(grant)
    await db_session.flush()
    return grant


def _scope(db_session):
    @asynccontextmanager
    async def scope():
        yield db_session
        await db_session.flush()

    return scope


def _token_for(grant: McpOAuthGrant, **overrides) -> str:
    args = dict(
        user_id=grant.user_id, household_id=grant.household_id, client_id=grant.client_id, client_name="Claude",
        grant_id=grant.id.hex, scopes=READ, ttl_seconds=900,
    )
    args.update(overrides)
    return mint_grant_token(**args).token


async def test_verifier_accepts_a_live_grant_and_fills_the_principal(client, db_session):
    user_id, household_id = await _home(client, db_session, "unit-live@example.com")
    grant = await _grant(db_session, user_id, household_id)
    verifier = VoltaTokenVerifier(session_factory=_scope(db_session), revocations=MemoryRevocationStore(), fail_closed=True)

    access = await verifier.verify_token(_token_for(grant))
    assert access is not None
    principal = principal_from_access_token(access)
    assert principal.client_name == "Claude" and principal.grant_id == grant.id.hex
    assert principal.client_id == grant.client_id and principal.household_id == household_id


async def test_verifier_refuses_a_grant_on_the_deny_list(client, db_session):
    user_id, household_id = await _home(client, db_session, "unit-deny@example.com")
    grant = await _grant(db_session, user_id, household_id)
    revocations = MemoryRevocationStore()
    verifier = VoltaTokenVerifier(session_factory=_scope(db_session), revocations=revocations, fail_closed=True)

    await revocations.revoke_grant(grant.id.hex, expires_at=time.time() + 60)
    assert await verifier.verify_token(_token_for(grant)) is None  # the grant row is still active


async def test_verifier_refuses_a_grant_revoked_in_the_database_even_without_a_deny_list_entry(client, db_session):
    user_id, household_id = await _home(client, db_session, "unit-db@example.com")
    grant = await _grant(db_session, user_id, household_id)
    verifier = VoltaTokenVerifier(session_factory=_scope(db_session), revocations=MemoryRevocationStore(), fail_closed=True)
    token = _token_for(grant)
    assert await verifier.verify_token(token) is not None

    grant.revoked_at = datetime.now(timezone.utc)
    await db_session.flush()
    assert await verifier.verify_token(token) is None


async def test_verifier_refuses_a_gid_that_does_not_match_the_token(client, db_session):
    user_id, household_id = await _home(client, db_session, "unit-mismatch@example.com")
    other_user, other_home = await _home(client, db_session, "unit-mismatch-2@example.com")
    grant = await _grant(db_session, user_id, household_id)
    other_grant = await _grant(db_session, other_user, other_home)
    verifier = VoltaTokenVerifier(session_factory=_scope(db_session), revocations=MemoryRevocationStore(), fail_closed=True)

    assert await verifier.verify_token(_token_for(grant, grant_id=other_grant.id.hex)) is None
    assert await verifier.verify_token(_token_for(grant, client_id=other_grant.client_id)) is None
    assert await verifier.verify_token(_token_for(grant, grant_id=uuid.uuid4().hex)) is None
    assert await verifier.verify_token(_token_for(grant, grant_id="not-a-uuid")) is None


# --- provider: rotation race, registration echo -------------------------------------------------------------------------


def _provider(db_session, clock, *, state=None) -> VoltaOAuthProvider:
    revocations = MemoryRevocationStore()
    return VoltaOAuthProvider(
        session_scope=_scope(db_session),
        state=state if state is not None else MemoryOAuthStateStore(clock=clock),
        revocations=revocations,
        verifier=VoltaTokenVerifier(session_factory=_scope(db_session), revocations=revocations, fail_closed=True),
        config=CONFIG,
        hasher=KeyedHasher("k"),
        clock=clock,
        client_ip=lambda: "203.0.113.9",
    )


async def test_two_exchanges_of_one_refresh_token_cannot_both_win(client, db_session):
    user_id, household_id = await _home(client, db_session, "unit-race@example.com")
    grant = await _grant(db_session, user_id, household_id)
    clock = FakeClock()
    grants = GrantService(OAuthRepository(db_session), MemoryRevocationStore(), CONFIG, clock=clock)
    issued = await grants.issue(grant, client_name="Claude", scopes=READ, with_refresh_token=True)
    provider = _provider(db_session, clock)
    info = await provider.get_client(grant.client_id)

    loaded_twice = [await provider.load_refresh_token(info, issued.refresh_token) for _ in range(2)]
    assert all(loaded_twice)  # both requests read it before either rotated it
    assert (await provider.exchange_refresh_token(info, loaded_twice[0], list(READ))).access_token
    with pytest.raises(TokenError, match="invalid_grant"):
        await provider.exchange_refresh_token(info, loaded_twice[1], list(READ))
    await db_session.refresh(grant)
    assert grant.revoked_at is not None and grant.revoked_reason == "reuse"


async def test_registration_stores_no_secret_and_hashes_the_ip(db_session):
    provider = _provider(db_session, FakeClock())
    info = OAuthClientInformationFull(
        client_id=str(uuid.uuid4()), client_secret="sdk-generated", redirect_uris=["http://127.0.0.1:1/cb"],
        token_endpoint_auth_method="client_secret_post", scope="energy:read bogus:scope", client_name="Claude",
    )
    await provider.register_client(info)

    row = await db_session.get(McpOAuthClient, info.client_id)
    assert row.scope == "energy:read" and row.registered_ip_hash == KeyedHasher("k").ip_hash("203.0.113.9")
    assert info.client_secret == KeyedHasher("k").client_secret(info.client_id)  # echoed to the client
    assert (await provider.get_client(info.client_id)).client_secret == info.client_secret


async def test_loading_a_used_refresh_token_refuses_it_and_revokes_the_grant(client, db_session):
    user_id, household_id = await _home(client, db_session, "unit-used@example.com")
    grant = await _grant(db_session, user_id, household_id)
    clock = FakeClock()
    grants = GrantService(OAuthRepository(db_session), MemoryRevocationStore(), CONFIG, clock=clock)
    issued = await grants.issue(grant, client_name=None, scopes=READ, with_refresh_token=True)
    provider = _provider(db_session, clock)
    info = await provider.get_client(grant.client_id)
    loaded = await provider.load_refresh_token(info, issued.refresh_token)
    await provider.exchange_refresh_token(info, loaded, list(READ))

    assert await provider.load_refresh_token(info, issued.refresh_token) is None
    await db_session.refresh(grant)
    assert grant.revoked_reason == "reuse"


async def test_a_code_loaded_by_another_client_is_refused_and_spent(db_session):
    clock = FakeClock()
    state = MemoryOAuthStateStore(clock=clock)
    provider = _provider(db_session, clock, state=state)
    owner = OAuthClientInformationFull(client_id="c1", redirect_uris=["http://127.0.0.1:1/cb"])
    thief = OAuthClientInformationFull(client_id="thief", redirect_uris=["http://127.0.0.1:1/cb"])
    await state.save_code(sha256_hex("the-code"), _code(clock))  # issued to client "c1"

    assert await provider.load_authorization_code(thief, "the-code") is None
    assert await provider.load_authorization_code(owner, "the-code") is None  # spent by the failed attempt


# --- connections list and the sweep -------------------------------------------------------------------------------------


async def test_connections_hide_grants_whose_tokens_are_all_gone(client, db_session):
    user_id, household_id = await _home(client, db_session, "unit-conn@example.com")
    user = await db_session.get(User, user_id)
    old = await _grant(db_session, user_id, household_id, created_at=datetime.now(timezone.utc) - timedelta(hours=2))
    live = await _grant(db_session, user_id, household_id)
    clock = FakeClock()
    grants = GrantService(OAuthRepository(db_session), MemoryRevocationStore(), CONFIG, clock=clock)
    await grants.issue(live, client_name="Claude", scopes=READ, with_refresh_token=True)

    service = ConsentService(db_session, state=MemoryOAuthStateStore(), revocations=MemoryRevocationStore(), config=CONFIG, clock=clock)
    listed = await service.connections(user)
    assert [view.grant.id for view in listed] == [live.id]
    assert old.revoked_at is None


async def test_sweep_deletes_expired_tokens_revokes_lapsed_grants_and_idle_clients(client, db_session):
    user_id, household_id = await _home(client, db_session, "unit-sweep@example.com")
    long_ago = datetime.now(timezone.utc) - timedelta(days=60)
    lapsed = await _grant(db_session, user_id, household_id, created_at=long_ago)
    db_session.add(
        McpOAuthRefreshToken(
            grant_id=lapsed.id, token_hash=sha256_hex(new_refresh_token()), expires_at=long_ago + timedelta(days=30),
            created_at=long_ago,
        )
    )
    active = await _grant(db_session, user_id, household_id)
    clock = FakeClock()
    await GrantService(OAuthRepository(db_session), MemoryRevocationStore(), CONFIG, clock=clock).issue(
        active, client_name=None, scopes=READ, with_refresh_token=True
    )
    await db_session.flush()

    result = await sweep(db_session, config=CONFIG, revocations=MemoryRevocationStore(), clock=clock)

    assert result.expired_refresh_tokens == 1 and result.lapsed_grants == 1 and result.deleted_clients == 1
    assert await db_session.get(McpOAuthClient, lapsed.client_id) is None
    assert await db_session.get(McpOAuthClient, active.client_id) is not None
    live_tokens = await db_session.scalar(select(func.count()).select_from(McpOAuthRefreshToken))
    assert live_tokens == 1
