"""MCP access tokens: minting, decoding, the /mcp token verifier, revocation stores and the token REST endpoints.

The token router is NOT mounted on `main.app` (the MCP server wiring mounts it only when MCP_ENABLED is set), and
adding it to the shared app here would change the app every other test module sees. So the router tests build a small
FastAPI app with the same exception handlers and limiter, bound to the same test transaction (`db_session`), and use
the shared `client` fixture only for signup, login and onboarding.
"""
from __future__ import annotations

import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import jwt
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.infra.redis import KEY_PREFIX, RedisProvider
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import register_exception_handlers
from app.core.metrics import MCP_AUTH_FAILURES, MCP_TOKENS
from app.core.rate_limit import limiter
from app.core.security import create_access_token
from app.mcp_server import auth as mcp_auth
from app.mcp_server.auth import (
    InvalidMcpToken,
    MemoryRevocationStore,
    MintedToken,
    RedisRevocationStore,
    VoltaTokenVerifier,
    build_revocation_store,
    current_principal,
    decode_mcp_token,
    get_revocation_store,
    mint_token,
    principal_from_access_token,
)
from app.mcp_server.contracts import (
    ALL_SCOPES,
    SCOPE_ACTIONS_PROPOSE,
    SCOPE_ENERGY_READ,
    SCOPE_KNOWLEDGE_READ,
    StoreUnavailableError,
)
from app.mcp_server.router import router as mcp_router
from app.models.user import User
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import HYBRID_SYSTEM, complete_hybrid_onboarding
from tests.redis_helpers import fresh_provider, needs_redis

TOKENS = "/integrations/mcp/tokens"
REVOKE = "/integrations/mcp/tokens/revoke"


# --- helpers / fixtures ------------------------------------------------------------------------------------------------


def _counter(metric, **labels) -> float:
    return metric.labels(**labels)._value.get()


def _raw(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


def _forge(**overrides) -> str:
    """A token signed with the real key whose claims differ from a valid one by `overrides` (None deletes)."""
    now = int(time.time())
    claims = {
        "sub": str(uuid.uuid4()),
        "hid": "home_x",
        "cid": "client",
        "scope": SCOPE_ENERGY_READ,
        "type": "mcp",
        "aud": settings.MCP_TOKEN_AUDIENCE,
        "iss": settings.MCP_ISSUER_URL,
        "iat": now,
        "exp": now + 600,
        "jti": uuid.uuid4().hex,
    }
    for key, value in overrides.items():
        if value is None:
            claims.pop(key, None)
        else:
            claims[key] = value
    return jwt.encode(claims, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def _mint(user_id: uuid.UUID, household_id: str = "home_x", **kw) -> MintedToken:
    args = dict(client_id="claude-desktop", scopes=[SCOPE_ENERGY_READ], ttl_minutes=30)
    args.update(kw)
    return mint_token(user_id=user_id, household_id=household_id, **args)


@pytest.fixture
def revocations() -> MemoryRevocationStore:
    return MemoryRevocationStore()


@pytest.fixture
def session_factory(db_session: AsyncSession):
    @asynccontextmanager
    async def factory():
        yield db_session

    return factory


@pytest.fixture
def verifier(session_factory, revocations) -> VoltaTokenVerifier:
    return VoltaTokenVerifier(session_factory=session_factory, revocations=revocations, fail_closed=True)


@pytest_asyncio.fixture
async def mcp_client(client, db_session: AsyncSession, revocations) -> AsyncGenerator[AsyncClient, None]:
    """The token router on its own app, sharing the test transaction and the test's revocation store."""
    app = FastAPI()
    app.state.limiter = limiter
    app.add_middleware(SlowAPIMiddleware)
    register_exception_handlers(app)
    app.include_router(mcp_router)

    async def _db():
        yield db_session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_revocation_store] = lambda: revocations
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def _user_id(db_session: AsyncSession, email: str) -> uuid.UUID:
    return (await db_session.execute(select(User.id).where(User.email == email))).scalar_one()


async def _onboarded(client, db_session, email: str) -> tuple[dict[str, str], uuid.UUID, str]:
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(client, headers)
    return headers, await _user_id(db_session, email), household_id


async def _incomplete(client, db_session, email: str) -> tuple[dict[str, str], uuid.UUID, str]:
    headers = await auth_headers(client, email)
    created = await client.put("/onboarding/system", json=dict(HYBRID_SYSTEM), headers=headers)
    assert created.status_code == 200, created.text
    return headers, await _user_id(db_session, email), created.json()["household_id"]


# --- minting and decoding ----------------------------------------------------------------------------------------------


def test_mint_decode_round_trip_and_every_claim():
    user_id = uuid.uuid4()
    now = datetime(2026, 12, 1, 10, 0, 0, 500_000, tzinfo=timezone.utc)
    minted = _mint(
        user_id, "home_abc", client_id="  claude-desktop  ",
        scopes=[SCOPE_KNOWLEDGE_READ, SCOPE_ENERGY_READ, SCOPE_ENERGY_READ], ttl_minutes=45, now=now,
    )
    raw = _raw(minted.token)
    assert raw["sub"] == str(user_id)
    assert raw["hid"] == "home_abc"
    assert raw["cid"] == "claude-desktop"
    assert raw["scope"] == f"{SCOPE_ENERGY_READ} {SCOPE_KNOWLEDGE_READ}"  # sorted, de-duplicated
    assert raw["type"] == "mcp"
    assert raw["aud"] == settings.MCP_TOKEN_AUDIENCE
    assert raw["iss"] == settings.MCP_ISSUER_URL
    assert raw["iat"] == int(now.replace(microsecond=0).timestamp())
    assert raw["exp"] == raw["iat"] + 45 * 60
    assert raw["jti"] == minted.token_id and len(raw["jti"]) == 32 and uuid.UUID(hex=raw["jti"]).version == 4
    assert jwt.get_unverified_header(minted.token)["alg"] == "HS256"

    assert minted.scopes == (SCOPE_ENERGY_READ, SCOPE_KNOWLEDGE_READ)
    assert minted.client_id == "claude-desktop" and minted.household_id == "home_abc"
    assert minted.expires_at == now.replace(microsecond=0) + timedelta(minutes=45)

    fresh = _mint(user_id, ttl_minutes=5)
    assert decode_mcp_token(fresh.token)["jti"] == fresh.token_id
    assert _mint(user_id).token_id != _mint(user_id).token_id


@pytest.mark.parametrize("scopes", [[], ["energy:write"], [SCOPE_ENERGY_READ, "admin"], ["  "]])
def test_scopes_must_be_a_non_empty_subset(scopes):
    with pytest.raises(ValueError):
        _mint(uuid.uuid4(), scopes=scopes)


def test_all_scopes_accepted():
    assert _mint(uuid.uuid4(), scopes=ALL_SCOPES).scopes == tuple(sorted(ALL_SCOPES))


@pytest.mark.parametrize("name", ["", "   ", "x" * 65, "bad/name", "emoji\u2603", "new\nline", "a;b"])
def test_client_name_rejected(name):
    with pytest.raises(ValueError):
        _mint(uuid.uuid4(), client_id=name)


@pytest.mark.parametrize("name", ["a", "x" * 64, "Claude Desktop 1.2_beta-3"])
def test_client_name_accepted(name):
    assert _mint(uuid.uuid4(), client_id=name).client_id == name


def test_ttl_bounds():
    top = settings.MCP_TOKEN_MAX_TTL_MINUTES
    assert _mint(uuid.uuid4(), ttl_minutes=1)
    assert _mint(uuid.uuid4(), ttl_minutes=top)
    for bad in (0, -5, top + 1):
        with pytest.raises(ValueError):
            _mint(uuid.uuid4(), ttl_minutes=bad)


def _reason(token: str) -> str:
    with pytest.raises(InvalidMcpToken) as info:
        decode_mcp_token(token)
    return info.value.reason


def test_decode_reasons():
    assert _reason(_forge(aud="someone-else")) == "wrong_type"
    assert _reason(_forge(aud=None)) == "wrong_type"
    assert _reason(_forge(type="access")) == "wrong_type"
    assert _reason(_forge(iss="https://evil.example")) == "invalid"
    assert _reason(_forge(exp=int(time.time()) - settings.JWT_LEEWAY_SECONDS - 60)) == "expired"
    assert _reason(jwt.encode(_raw(_forge()), "not-the-key", algorithm="HS256")) == "invalid"
    assert _reason("not.a.jwt") == "invalid"
    assert _reason("") == "invalid"
    for claim in ("sub", "hid", "cid", "scope", "jti", "iat"):
        assert _reason(_forge(**{claim: None})) == "invalid", claim
    assert _reason(_forge(sub="not-a-uuid")) == "invalid"
    assert _reason(_forge(scope="energy:read root")) == "invalid"
    assert _reason(_forge(hid="")) == "invalid"
    # the audience may be a list that contains ours
    assert decode_mcp_token(_forge(aud=[settings.MCP_TOKEN_AUDIENCE, "other"]))["type"] == "mcp"


def test_decode_respects_leeway():
    assert decode_mcp_token(_forge(exp=int(time.time()) - 2))  # inside JWT_LEEWAY_SECONDS


def test_login_access_token_is_not_an_mcp_token():
    assert _reason(create_access_token(uuid.uuid4())) == "wrong_type"


async def test_rest_api_refuses_an_mcp_token(client, db_session):
    """Documents the REST side: get_current_user requires type=access (and PyJWT refuses an unexpected `aud`)."""
    headers, user_id, household_id = await _onboarded(client, db_session, "mcp-rest@example.com")
    assert (await client.get("/auth/me", headers=headers)).status_code == 200
    minted = _mint(user_id, household_id)
    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {minted.token}"})
    assert response.status_code == 401
    assert response.json()["success"] is False


# --- verifier ------------------------------------------------------------------------------------------------------------


async def test_verifier_accepts_and_builds_access_token(client, db_session, verifier):
    _, user_id, household_id = await _onboarded(client, db_session, "mcp-ok@example.com")
    minted = _mint(user_id, household_id, scopes=[SCOPE_KNOWLEDGE_READ, SCOPE_ENERGY_READ])
    token = await verifier.verify_token(minted.token)
    assert isinstance(token, AccessToken)
    assert token.token == minted.token
    assert token.client_id == "claude-desktop"
    assert token.scopes == [SCOPE_ENERGY_READ, SCOPE_KNOWLEDGE_READ]
    assert token.expires_at == int(minted.expires_at.timestamp())
    assert token.resource == settings.MCP_PUBLIC_URL
    assert token.subject == str(user_id)
    assert token.claims == {
        "hid": household_id, "jti": minted.token_id, "iss": settings.MCP_ISSUER_URL,
        "aud": settings.MCP_TOKEN_AUDIENCE, "cid": "claude-desktop",
    }


async def _refused(verifier, token: str, reason: str) -> None:
    before = _counter(MCP_AUTH_FAILURES, reason=reason)
    assert await verifier.verify_token(token) is None
    assert _counter(MCP_AUTH_FAILURES, reason=reason) == before + 1


async def test_verifier_refuses_bad_tokens(verifier):
    await _refused(verifier, create_access_token(uuid.uuid4()), "wrong_type")
    await _refused(verifier, _forge(aud="other"), "wrong_type")
    await _refused(verifier, _forge(iss="https://evil.example"), "invalid")
    await _refused(verifier, "garbage", "invalid")
    await _refused(verifier, _forge(exp=int(time.time()) - 3600), "expired")


async def test_verifier_inactive_or_unknown_user(client, db_session, verifier):
    _, user_id, household_id = await _onboarded(client, db_session, "mcp-inactive@example.com")
    await _refused(verifier, _mint(uuid.uuid4(), household_id).token, "inactive_user")
    user = await db_session.get(User, user_id)
    user.is_active = False
    await db_session.flush()
    await _refused(verifier, _mint(user_id, household_id).token, "inactive_user")


async def test_verifier_home_rules(client, db_session, verifier):
    _, user_id, household_id = await _onboarded(client, db_session, "mcp-home-a@example.com")
    _, _, other_home = await _onboarded(client, db_session, "mcp-home-b@example.com")
    _, inc_user, inc_home = await _incomplete(client, db_session, "mcp-home-c@example.com")
    await _refused(verifier, _mint(user_id, "home_doesnotexist").token, "no_home")
    await _refused(verifier, _mint(user_id, other_home).token, "no_home")  # someone else's home
    await _refused(verifier, _mint(inc_user, inc_home).token, "no_home")  # onboarding not complete
    assert await verifier.verify_token(_mint(user_id, household_id).token) is not None


async def test_verifier_refuses_revoked(client, db_session, verifier, revocations):
    _, user_id, household_id = await _onboarded(client, db_session, "mcp-revoked@example.com")
    minted = _mint(user_id, household_id)
    other = _mint(user_id, household_id)
    await revocations.revoke(minted.token_id, expires_at=time.time() + 600)
    await _refused(verifier, minted.token, "revoked")
    assert await verifier.verify_token(other.token) is not None


class _DownStore:
    async def revoke(self, token_id: str, *, expires_at: float) -> None:
        raise StoreUnavailableError("down")

    async def is_revoked(self, token_id: str) -> bool:
        raise StoreUnavailableError("down")


async def test_store_down_fail_closed_vs_open(client, db_session, session_factory):
    _, user_id, household_id = await _onboarded(client, db_session, "mcp-down@example.com")
    token = _mint(user_id, household_id).token
    closed = VoltaTokenVerifier(session_factory=session_factory, revocations=_DownStore(), fail_closed=True)
    await _refused(closed, token, "store_unavailable")
    opened = VoltaTokenVerifier(session_factory=session_factory, revocations=_DownStore(), fail_closed=False)
    accepted = await opened.verify_token(token)
    assert accepted is not None and accepted.subject == str(user_id)


async def test_fail_open_still_checks_the_home(client, db_session, session_factory):
    _, user_id, _ = await _onboarded(client, db_session, "mcp-down2@example.com")
    opened = VoltaTokenVerifier(session_factory=session_factory, revocations=_DownStore(), fail_closed=False)
    await _refused(opened, _mint(user_id, "home_nope").token, "no_home")


async def test_verifier_never_raises(revocations):
    @asynccontextmanager
    async def broken():
        raise RuntimeError("db down")
        yield  # pragma: no cover

    verifier = VoltaTokenVerifier(session_factory=broken, revocations=revocations, fail_closed=True)
    assert await verifier.verify_token(_mint(uuid.uuid4()).token) is None


async def test_verifier_does_not_log_the_token(client, db_session, verifier, caplog):
    caplog.set_level("DEBUG", logger="volta.mcp")
    _, user_id, _ = await _onboarded(client, db_session, "mcp-log@example.com")
    minted = _mint(user_id, "home_missing")
    assert await verifier.verify_token(minted.token) is None
    assert caplog.records and minted.token not in caplog.text and minted.token_id in caplog.text


# --- principal -------------------------------------------------------------------------------------------------------------


def _access(**overrides) -> AccessToken:
    fields = dict(
        token="t", client_id="claude-desktop", scopes=[SCOPE_ENERGY_READ, SCOPE_ACTIONS_PROPOSE],
        expires_at=int(time.time()) + 60, resource=settings.MCP_PUBLIC_URL, subject=str(uuid.uuid4()),
        claims={"hid": "home_a", "jti": "j1", "iss": settings.MCP_ISSUER_URL, "aud": "volta-mcp", "cid": "claude-desktop"},
    )
    fields.update(overrides)
    return AccessToken(**fields)


def test_principal_round_trip():
    token = _access()
    principal = principal_from_access_token(token)
    assert principal.user_id == uuid.UUID(token.subject)
    assert principal.household_id == "home_a"
    assert principal.client_id == "claude-desktop"
    assert principal.token_id == "j1"
    assert principal.scopes == frozenset({SCOPE_ENERGY_READ, SCOPE_ACTIONS_PROPOSE})
    assert principal.has(SCOPE_ACTIONS_PROPOSE) and not principal.has(SCOPE_KNOWLEDGE_READ)


@pytest.mark.parametrize(
    "overrides",
    [{"subject": None}, {"claims": None}, {"claims": {"jti": "j1", "cid": "c"}}, {"claims": {"hid": "h", "cid": "c"}}],
)
def test_principal_missing_claims(overrides):
    with pytest.raises(ValueError):
        principal_from_access_token(_access(**overrides))


async def test_principal_from_verified_token(client, db_session, verifier):
    _, user_id, household_id = await _onboarded(client, db_session, "mcp-principal@example.com")
    minted = _mint(user_id, household_id)
    principal = principal_from_access_token(await verifier.verify_token(minted.token))
    assert (principal.user_id, principal.household_id, principal.token_id) == (user_id, household_id, minted.token_id)


def test_current_principal_from_context():
    assert current_principal() is None
    reset = auth_context_var.set(AuthenticatedUser(_access()))
    try:
        principal = current_principal()
        assert principal is not None and principal.household_id == "home_a"
    finally:
        auth_context_var.reset(reset)
    reset = auth_context_var.set(AuthenticatedUser(_access(claims={})))
    try:
        assert current_principal() is None
    finally:
        auth_context_var.reset(reset)


# --- revocation stores ---------------------------------------------------------------------------------------------------


async def test_memory_store_expiry_and_bound():
    now = [1000.0]
    store = MemoryRevocationStore(clock=lambda: now[0], max_entries=3)
    await store.revoke("past", expires_at=999.0)
    assert not await store.is_revoked("past") and len(store) == 0
    await store.revoke("a", expires_at=1100.0)
    await store.revoke("b", expires_at=1200.0)
    await store.revoke("c", expires_at=1300.0)
    assert all([await store.is_revoked(j) for j in "abc"])
    await store.revoke("d", expires_at=1400.0)  # full: drops "a", the one closest to expiry
    assert len(store) == 3 and not await store.is_revoked("a") and await store.is_revoked("d")
    now[0] = 1250.0
    assert not await store.is_revoked("b") and await store.is_revoked("c")
    await store.revoke("e", expires_at=1500.0)  # expired entries evicted first, nothing live dropped
    assert await store.is_revoked("c") and await store.is_revoked("d") and await store.is_revoked("e")


async def test_memory_store_keeps_the_later_expiry():
    store = MemoryRevocationStore(clock=lambda: 0.0)
    await store.revoke("x", expires_at=100.0)
    await store.revoke("x", expires_at=50.0)
    assert len(store) == 1
    store._clock = lambda: 75.0
    assert await store.is_revoked("x")


async def test_redis_store_unavailable_raises():
    provider = RedisProvider("redis://127.0.0.1:1/0", cooldown_seconds=0.0, connect_timeout=0.05)
    store = RedisRevocationStore(provider)
    with pytest.raises(StoreUnavailableError):
        await store.is_revoked("j")
    with pytest.raises(StoreUnavailableError):
        await store.revoke("j", expires_at=time.time() + 60)
    await provider.close()


def test_build_revocation_store(monkeypatch):
    monkeypatch.setattr(settings, "MCP_STORE", "memory")
    assert isinstance(build_revocation_store(settings), MemoryRevocationStore)
    monkeypatch.setattr(settings, "MCP_STORE", "redis")
    provider = RedisProvider("redis://127.0.0.1:1/0")
    store = build_revocation_store(settings, provider)
    assert isinstance(store, RedisRevocationStore) and store._provider is provider


@needs_redis
async def test_redis_store_round_trip():
    async with fresh_provider() as provider:
        store = RedisRevocationStore(provider)
        assert not await store.is_revoked("j1")
        await store.revoke("j1", expires_at=time.time() + 120)
        await store.revoke("old", expires_at=time.time() - 5)
        assert await store.is_revoked("j1") and not await store.is_revoked("old")
        client = await provider.client()
        ttl = await client.ttl(f"{KEY_PREFIX}mcp:revoked:j1")
        assert 100 < ttl <= 120
        assert not await client.exists(f"{KEY_PREFIX}mcp:revoked:old")


@needs_redis
async def test_redis_store_with_verifier(client, db_session, session_factory):
    _, user_id, household_id = await _onboarded(client, db_session, "mcp-redis@example.com")
    async with fresh_provider() as provider:
        store = RedisRevocationStore(provider)
        verifier = VoltaTokenVerifier(session_factory=session_factory, revocations=store, fail_closed=True)
        minted = _mint(user_id, household_id)
        assert await verifier.verify_token(minted.token) is not None
        await store.revoke(minted.token_id, expires_at=time.time() + 60)
        await _refused(verifier, minted.token, "revoked")


# --- router --------------------------------------------------------------------------------------------------------------


async def test_issue_token_happy_path(client, mcp_client, db_session, verifier):
    headers, user_id, household_id = await _onboarded(client, db_session, "mcp-mint@example.com")
    before = _counter(MCP_TOKENS, event="issued")
    response = await mcp_client.post(TOKENS, json={"client_name": " Claude Desktop "}, headers=headers)
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["token_type"] == "Bearer"
    assert body["household_id"] == household_id
    assert body["client_id"] == "Claude Desktop"
    assert body["scopes"] == [SCOPE_ENERGY_READ, SCOPE_KNOWLEDGE_READ]  # default: read only
    assert body["mcp_url"] == settings.MCP_PUBLIC_URL
    raw = _raw(body["access_token"])
    assert raw["jti"] == body["token_id"] and raw["sub"] == str(user_id)
    assert raw["exp"] - raw["iat"] == settings.MCP_TOKEN_TTL_MINUTES * 60
    assert datetime.fromisoformat(body["expires_at"]).timestamp() == raw["exp"]
    assert _counter(MCP_TOKENS, event="issued") == before + 1
    assert await verifier.verify_token(body["access_token"]) is not None


async def test_issue_token_explicit_options(client, mcp_client, db_session):
    headers, _, household_id = await _onboarded(client, db_session, "mcp-mint2@example.com")
    response = await mcp_client.post(
        TOKENS,
        json={"client_name": "installer", "household_id": household_id, "scopes": [SCOPE_ACTIONS_PROPOSE],
              "ttl_minutes": settings.MCP_TOKEN_MAX_TTL_MINUTES},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    raw = _raw(response.json()["access_token"])
    assert raw["scope"] == SCOPE_ACTIONS_PROPOSE
    assert raw["exp"] - raw["iat"] == settings.MCP_TOKEN_MAX_TTL_MINUTES * 60


async def test_issue_token_for_someone_elses_home_is_404(client, mcp_client, db_session):
    headers, _, _ = await _onboarded(client, db_session, "mcp-own@example.com")
    _, _, other_home = await _onboarded(client, db_session, "mcp-other@example.com")
    for hid in (other_home, "home_unknown123"):
        response = await mcp_client.post(TOKENS, json={"client_name": "c", "household_id": hid}, headers=headers)
        assert response.status_code == 404, response.text
        assert response.json() == {"success": False, "error": {"code": "home_not_found", "message": "Home not found."}}


async def test_issue_token_incomplete_home_is_403(client, mcp_client, db_session):
    headers, _, inc_home = await _incomplete(client, db_session, "mcp-inc@example.com")
    explicit = await mcp_client.post(TOKENS, json={"client_name": "c", "household_id": inc_home}, headers=headers)
    assert explicit.status_code == 403, explicit.text
    primary = await mcp_client.post(TOKENS, json={"client_name": "c"}, headers=headers)
    assert primary.status_code == 403, primary.text
    assert primary.json()["success"] is False


async def test_issue_token_no_home_at_all_is_403(client, mcp_client):
    headers = await auth_headers(client, "mcp-nohome@example.com")
    assert (await mcp_client.post(TOKENS, json={"client_name": "c"}, headers=headers)).status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"client_name": "c", "scopes": ["root"]},
        {"client_name": "c", "scopes": []},
        {"client_name": "bad/name"},
        {"client_name": ""},
        {"client_name": "c", "ttl_minutes": 0},
        {"client_name": "c", "ttl_minutes": 10**6},
        {"client_name": "c", "unexpected": True},
        {},
    ],
)
async def test_issue_token_bad_requests_are_400(client, mcp_client, db_session, body):
    headers, _, _ = await _onboarded(client, db_session, "mcp-bad@example.com")
    response = await mcp_client.post(TOKENS, json=body, headers=headers)
    assert response.status_code == 400, response.text
    assert response.json()["success"] is False


async def test_endpoints_require_login(client, mcp_client, db_session):
    assert (await mcp_client.post(TOKENS, json={"client_name": "c"})).status_code == 401
    assert (await mcp_client.post(REVOKE, json={"token": "x"})).status_code == 401
    _, user_id, household_id = await _onboarded(client, db_session, "mcp-tokauth@example.com")
    mcp_token = {"Authorization": f"Bearer {_mint(user_id, household_id).token}"}
    # an MCP token cannot mint more MCP tokens
    assert (await mcp_client.post(TOKENS, json={"client_name": "c"}, headers=mcp_token)).status_code == 401


async def test_revoke_own_token_then_verifier_refuses(client, mcp_client, db_session, verifier, revocations):
    headers, _, _ = await _onboarded(client, db_session, "mcp-rev@example.com")
    token = (await mcp_client.post(TOKENS, json={"client_name": "c"}, headers=headers)).json()["access_token"]
    assert await verifier.verify_token(token) is not None
    before = _counter(MCP_TOKENS, event="revoked")
    response = await mcp_client.post(REVOKE, json={"token": token}, headers=headers)
    assert response.status_code == 204, response.text
    assert _counter(MCP_TOKENS, event="revoked") == before + 1
    await _refused(verifier, token, "revoked")
    # deny-listed until exp + leeway (the verifier accepts a token that long)
    raw = _raw(token)
    assert revocations.revoked_until(raw["jti"]) == raw["exp"] + settings.JWT_LEEWAY_SECONDS


async def test_revoke_someone_elses_token_is_404(client, mcp_client, db_session, verifier, revocations):
    headers_a, _, _ = await _onboarded(client, db_session, "mcp-rev-a@example.com")
    headers_b, _, _ = await _onboarded(client, db_session, "mcp-rev-b@example.com")
    token_b = (await mcp_client.post(TOKENS, json={"client_name": "c"}, headers=headers_b)).json()["access_token"]
    response = await mcp_client.post(REVOKE, json={"token": token_b}, headers=headers_a)
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "mcp_token_not_found"
    assert len(revocations) == 0
    assert await verifier.verify_token(token_b) is not None


async def test_revoke_invalid_token_is_404(client, mcp_client, db_session):
    headers, _, _ = await _onboarded(client, db_session, "mcp-rev-bad@example.com")
    login_token = headers["Authorization"].split(" ", 1)[1]
    for token in ("garbage", login_token, _forge(iss="https://evil.example")):
        assert (await mcp_client.post(REVOKE, json={"token": token}, headers=headers)).status_code == 404


async def test_revoke_expired_token_is_204_noop(client, mcp_client, db_session, revocations):
    headers, user_id, household_id = await _onboarded(client, db_session, "mcp-rev-exp@example.com")
    expired = _mint(user_id, household_id, now=datetime.now(timezone.utc) - timedelta(hours=2), ttl_minutes=5)
    before = _counter(MCP_TOKENS, event="revoked")
    response = await mcp_client.post(REVOKE, json={"token": expired.token}, headers=headers)
    assert response.status_code == 204, response.text
    assert len(revocations) == 0 and _counter(MCP_TOKENS, event="revoked") == before


async def test_revoke_store_down_is_503(client, mcp_client, db_session):
    headers, _, _ = await _onboarded(client, db_session, "mcp-rev-503@example.com")
    token = (await mcp_client.post(TOKENS, json={"client_name": "c"}, headers=headers)).json()["access_token"]
    mcp_client._transport.app.dependency_overrides[get_revocation_store] = lambda: _DownStore()
    response = await mcp_client.post(REVOKE, json={"token": token}, headers=headers)
    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "mcp_store_unavailable"


def test_module_logger_name():
    assert mcp_auth.logger.name == "volta.mcp"
