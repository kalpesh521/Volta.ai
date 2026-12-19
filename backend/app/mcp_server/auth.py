"""
MCP access tokens: minting, verification, revocation, and the `Principal` behind an MCP request.

Design
------
A signed-in Volta user mints a short-lived token for ONE named client (e.g. "claude-desktop") and ONE home through
`POST /integrations/mcp/tokens` (see `router.py`) and pastes it into the client's MCP config. The token is a JWT:

    sub   user id                      hid   household id the token is bound to
    cid   client name the user gave    scope space-separated, sorted subset of `ALL_SCOPES`
    type  "mcp"                        aud   settings.MCP_TOKEN_AUDIENCE
    iss   settings.MCP_ISSUER_URL      iat / exp / jti (uuid4 hex)

Tokens issued by the OAuth authorization server (`app/mcp_server/oauth`) have the same format, with `cid` set to the
registered OAuth client_id, plus two claims hand-minted tokens do not have:

    gid   the grant (connection) id    cnm   the client's display name (self-declared, sanitised, <= 64 chars)

`VoltaTokenVerifier` implements the MCP SDK's `TokenVerifier`. For every request to `/mcp` it checks, in order:
signature/expiry/type/audience/issuer/claims, the deny-list (`RevocationStore`), for OAuth tokens that the grant is
neither on the deny-list nor revoked in the database, that the user exists and is active, and that the home still
exists, belongs to that user and has finished onboarding. Any failure returns `None` (the SDK
answers 401) and counts `MCP_AUTH_FAILURES{reason}`. Tools then read the caller from `current_principal()`; they
never take a user or household argument.

Threat model
------------
* A normal login token presented to /mcp: refused (`type` must be "mcp" and `aud` must match), reason `wrong_type`.
* An MCP token presented to the REST API: `app.core.deps.get_current_user` requires `type == "access"` and PyJWT
  rejects a token carrying `aud` when no audience is expected, so it is refused there (covered by a test).
* A leaked token: short TTL (default `MCP_TOKEN_TTL_MINUTES`, max `MCP_TOKEN_MAX_TTL_MINUTES`), one home, explicit
  scopes, and the owner can revoke it; revocation lasts until the token's own expiry plus the decode leeway.
* A token for a home the user no longer owns, a deactivated user, or a home whose onboarding was reset: refused on
  every request, because those facts are re-read from the database rather than trusted from the token.
* Deny-list outage: `fail_closed=True` refuses every token (`store_unavailable`); `False` allows it and logs a
  warning. The caller passes `fail_closed = settings.ENVIRONMENT.lower() == "production"`, so production never
  serves a possibly revoked token, while a developer without Redis can still use the server.
* Tokens never appear in logs: only the user id, client name and jti are logged.

Known limits
------------
* Hand-minted developer tokens (no `gid`) cannot be listed or revoked as a connection; OAuth tokens can (the user
  deletes the connection in the app, which revokes the grant).
* Tokens are signed with `JWT_SECRET_KEY`, the same HS256 key as login tokens; `type` and `aud` keep them apart.
  A dedicated (ideally asymmetric) MCP signing key would limit the blast radius of a key leak.
* Tokens are stateless: the server keeps no list of issued tokens, so a user cannot list them, and revoking needs
  the token itself. Changing `JWT_SECRET_KEY` invalidates every token at once.
* `MemoryRevocationStore` is per process: with several workers or replicas use `MCP_STORE=redis`.
"""
from __future__ import annotations

import logging
import math
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

import jwt
from fastapi import status
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.infra.redis import KEY_PREFIX, RedisProvider, get_redis_provider
from app.core.config import Settings, settings
from app.core.exceptions import AppError
from app.core.metrics import MCP_AUTH_FAILURES, MCP_LEDGER_ERRORS
from app.mcp_server.contracts import ALL_SCOPES, Principal, RevocationStore, StoreUnavailableError
from app.mcp_server.oauth.models import McpOAuthGrant
from app.models.user import User
from app.modules.onboarding.repository import OnboardingRepository

logger = logging.getLogger("volta.mcp")

TOKEN_TYPE = "mcp"
_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9._ -]{1,64}$")
_REQUIRED_CLAIMS = ("sub", "hid", "cid", "scope", "type", "aud", "iss", "iat", "exp", "jti")
_OPTIONAL_CLAIMS = ("gid", "cnm")  # OAuth-issued tokens only
_MAX_CLAIM_LEN = 128
CLIENT_NAME_CLAIM_MAX = 64
_UNPRINTABLE_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")

FAILURE_REASONS = frozenset(
    {"invalid", "expired", "wrong_type", "revoked", "no_home", "inactive_user", "store_unavailable"}
)


# --- Errors -----------------------------------------------------------------------------------------------------------


class InvalidMcpToken(Exception):
    """A token that is not a usable MCP token. `reason` is one of "invalid", "expired", "wrong_type"."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class McpTokenRequestError(AppError):
    """A mint request the server will not honour (bad client name, scopes or TTL)."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_mcp_token_request"


class McpTokenNotFoundError(AppError):
    """Revoke of a token that is not the caller's (or is not a Volta MCP token at all): no existence leak."""

    status_code = status.HTTP_404_NOT_FOUND
    code = "mcp_token_not_found"

    def __init__(self, message: str = "Token not found.") -> None:
        super().__init__(message)


class McpHomeNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "home_not_found"

    def __init__(self, message: str = "Home not found.") -> None:
        super().__init__(message)


class McpStoreUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "mcp_store_unavailable"

    def __init__(self, message: str = "Token revocation is temporarily unavailable. Try again shortly.") -> None:
        super().__init__(message)


# --- Minting ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MintedToken:
    token: str
    token_id: str
    expires_at: datetime
    scopes: tuple[str, ...]
    household_id: str
    client_id: str


def normalize_client_id(client_id: str) -> str:
    """Trimmed client name, 1-64 chars of letters, digits, '.', '_', '-' and space. Raises ValueError."""
    value = (client_id or "").strip()
    if not _CLIENT_ID_RE.fullmatch(value):
        raise ValueError("client name must be 1-64 characters: letters, digits, space, '.', '_' or '-'")
    return value


def normalize_scopes(scopes: Iterable[str]) -> tuple[str, ...]:
    """Sorted, de-duplicated scopes; a non-empty subset of `ALL_SCOPES`. Raises ValueError."""
    requested = {s.strip() for s in scopes if isinstance(s, str) and s.strip()}
    if not requested:
        raise ValueError("at least one scope is required")
    unknown = requested - ALL_SCOPES
    if unknown:
        raise ValueError(f"unknown scope(s): {', '.join(sorted(unknown))}")
    return tuple(sorted(requested))


def display_client_name(name: str | None) -> str | None:
    """A client's self-declared name made safe to show and log: invisible/control characters removed, whitespace
    collapsed, at most `CLIENT_NAME_CLAIM_MAX` characters. None when nothing printable is left."""
    cleaned = " ".join(_UNPRINTABLE_RE.sub("", name or "").split())
    return cleaned[:CLIENT_NAME_CLAIM_MAX] or None


def _normalize_household_id(household_id: str) -> str:
    hid = (household_id or "").strip()
    if not hid or len(hid) > 64:
        raise ValueError("household_id is required")
    return hid


def _sign(
    *,
    user_id: uuid.UUID,
    household_id: str,
    client_id: str,
    scopes: tuple[str, ...],
    lifetime: timedelta,
    now: datetime | None,
    extra_claims: dict[str, str] | None = None,
) -> MintedToken:
    """Sign an MCP JWT from already-validated parts. The one place the token format is written."""
    issued = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    expires = issued + lifetime
    jti = uuid.uuid4().hex
    payload = {
        "sub": str(user_id),
        "hid": household_id,
        "cid": client_id,
        "scope": " ".join(scopes),
        "type": TOKEN_TYPE,
        "aud": settings.MCP_TOKEN_AUDIENCE,
        "iss": settings.MCP_ISSUER_URL,
        "iat": int(issued.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": jti,
        **(extra_claims or {}),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return MintedToken(
        token=token, token_id=jti, expires_at=expires, scopes=scopes, household_id=household_id, client_id=client_id
    )


def mint_token(
    *,
    user_id: uuid.UUID,
    household_id: str,
    client_id: str,
    scopes: Iterable[str],
    ttl_minutes: int,
    now: datetime | None = None,
) -> MintedToken:
    """Sign a developer MCP token. Validates client name, scopes and TTL (ValueError); does NOT check home ownership."""
    if isinstance(ttl_minutes, bool) or not isinstance(ttl_minutes, int):
        raise ValueError("ttl_minutes must be an integer")
    if not 1 <= ttl_minutes <= settings.MCP_TOKEN_MAX_TTL_MINUTES:
        raise ValueError(f"ttl_minutes must be between 1 and {settings.MCP_TOKEN_MAX_TTL_MINUTES}")
    return _sign(
        user_id=user_id,
        household_id=_normalize_household_id(household_id),
        client_id=normalize_client_id(client_id),
        scopes=normalize_scopes(scopes),
        lifetime=timedelta(minutes=ttl_minutes),
        now=now,
    )


def mint_grant_token(
    *,
    user_id: uuid.UUID,
    household_id: str,
    client_id: str,
    client_name: str | None,
    grant_id: str,
    scopes: Iterable[str],
    ttl_seconds: int,
    now: datetime | None = None,
) -> MintedToken:
    """Sign an access token for an OAuth grant: the developer format plus `gid` and (when printable) `cnm`.
    Validates its inputs (ValueError); the caller has already checked the grant, the user and the home."""
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or ttl_seconds < 1:
        raise ValueError("ttl_seconds must be a positive integer")
    gid = (grant_id or "").strip()
    if not gid or len(gid) > _MAX_CLAIM_LEN:
        raise ValueError("grant_id is required")
    extra = {"gid": gid}
    name = display_client_name(client_name)
    if name:
        extra["cnm"] = name
    return _sign(
        user_id=user_id,
        household_id=_normalize_household_id(household_id),
        client_id=normalize_client_id(client_id),
        scopes=normalize_scopes(scopes),
        lifetime=timedelta(seconds=ttl_seconds),
        now=now,
        extra_claims=extra,
    )


# --- Decoding ---------------------------------------------------------------------------------------------------------


def _audience_matches(aud: Any) -> bool:
    expected = settings.MCP_TOKEN_AUDIENCE
    if isinstance(aud, str):
        return aud == expected
    if isinstance(aud, list):
        return expected in aud
    return False


def _decode(token: str, *, verify_exp: bool) -> dict:
    if not isinstance(token, str) or not token.strip():
        raise InvalidMcpToken("invalid")
    try:
        # Audience and issuer are checked by hand below so a login token (no `aud`) reports `wrong_type`, not a
        # generic missing-claim error. The signature and `exp` are verified here.
        claims = jwt.decode(
            token.strip(),
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            leeway=settings.JWT_LEEWAY_SECONDS,
            options={"verify_aud": False, "verify_exp": verify_exp, "require": ["exp", "iat"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise InvalidMcpToken("expired") from exc
    except jwt.PyJWTError as exc:
        raise InvalidMcpToken("invalid") from exc

    if claims.get("type") != TOKEN_TYPE or not _audience_matches(claims.get("aud")):
        raise InvalidMcpToken("wrong_type")
    if claims.get("iss") != settings.MCP_ISSUER_URL:
        raise InvalidMcpToken("invalid")
    for name in _REQUIRED_CLAIMS:
        value = claims.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            raise InvalidMcpToken("invalid")
    for name in ("sub", "hid", "cid", "scope", "jti"):
        if not isinstance(claims[name], str) or len(claims[name]) > _MAX_CLAIM_LEN:
            raise InvalidMcpToken("invalid")
    for name in _OPTIONAL_CLAIMS:
        value = claims.get(name)
        if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > _MAX_CLAIM_LEN):
            raise InvalidMcpToken("invalid")
    try:
        uuid.UUID(claims["sub"])
        normalize_scopes(claims["scope"].split(" "))
    except ValueError as exc:
        raise InvalidMcpToken("invalid") from exc
    return claims


def decode_mcp_token(token: str) -> dict:
    """Verified claims of an MCP token. Raises `InvalidMcpToken` with reason "invalid", "expired" or "wrong_type"."""
    return _decode(token, verify_exp=True)


def decode_mcp_token_allow_expired(token: str) -> dict:
    """Like `decode_mcp_token`, but an expired token is returned (used by revoke, where expiry makes it a no-op)."""
    return _decode(token, verify_exp=False)


# --- Revocation stores ------------------------------------------------------------------------------------------------


class _ExpiringDenyList:
    """Ids denied until a deadline. Bounded: expired entries are evicted on write; when still full, the entry closest
    to its own expiry is dropped (logged), which is the one whose token would stop working soonest anyway."""

    def __init__(self, *, clock: Callable[[], float], max_entries: int, kind: str) -> None:
        self._clock = clock
        self._max = max_entries
        self._kind = kind
        self._denied: dict[str, float] = {}

    def _evict_expired(self, now: float) -> None:
        for key in [k for k, exp in self._denied.items() if exp <= now]:
            del self._denied[key]

    def deny(self, key: str, expires_at: float) -> None:
        now = self._clock()
        if expires_at <= now:
            return
        self._evict_expired(now)
        if key not in self._denied and len(self._denied) >= self._max:
            victim = min(self._denied, key=self._denied.__getitem__)
            del self._denied[victim]
            logger.warning("mcp %s deny-list full (%d); dropped the entry closest to expiry", self._kind, self._max)
        self._denied[key] = max(expires_at, self._denied.get(key, 0.0))

    def denied_until(self, key: str) -> float | None:
        return self._denied.get(key)

    def is_denied(self, key: str) -> bool:
        expires_at = self._denied.get(key)
        if expires_at is None:
            return False
        if expires_at <= self._clock():
            del self._denied[key]
            return False
        return True

    def __len__(self) -> int:
        return len(self._denied)


class MemoryRevocationStore:
    """Per-process deny-lists for token ids (jti) and OAuth grant ids (gid). `len()` counts token ids."""

    def __init__(self, *, clock: Callable[[], float] = time.time, max_entries: int = 10_000) -> None:
        self._tokens = _ExpiringDenyList(clock=clock, max_entries=max_entries, kind="token")
        self._grants = _ExpiringDenyList(clock=clock, max_entries=max_entries, kind="grant")

    async def revoke(self, token_id: str, *, expires_at: float) -> None:
        self._tokens.deny(token_id, expires_at)

    async def is_revoked(self, token_id: str) -> bool:
        return self._tokens.is_denied(token_id)

    def revoked_until(self, token_id: str) -> float | None:
        """When the deny-list entry for a token id lapses (None when there is none). For inspection and tests."""
        return self._tokens.denied_until(token_id)

    async def revoke_grant(self, grant_id: str, *, expires_at: float) -> None:
        self._grants.deny(grant_id, expires_at)

    async def is_grant_revoked(self, grant_id: str) -> bool:
        return self._grants.is_denied(grant_id)

    def __len__(self) -> int:
        return len(self._tokens)


class RedisRevocationStore:
    """Deny-list in Redis: one key per revoked jti, expiring when the token would have. Shared by every replica."""

    def __init__(self, provider: RedisProvider, *, clock: Callable[[], float] = time.time) -> None:
        self._provider = provider
        self._clock = clock

    @staticmethod
    def key(token_id: str) -> str:
        return f"{KEY_PREFIX}mcp:revoked:{token_id}"

    @staticmethod
    def grant_key(grant_id: str) -> str:
        return f"{KEY_PREFIX}mcp:revoked-grant:{grant_id}"

    async def revoke(self, token_id: str, *, expires_at: float) -> None:
        await self._deny(self.key(token_id), expires_at)

    async def is_revoked(self, token_id: str) -> bool:
        return await self._is_denied(self.key(token_id))

    async def revoke_grant(self, grant_id: str, *, expires_at: float) -> None:
        await self._deny(self.grant_key(grant_id), expires_at)

    async def is_grant_revoked(self, grant_id: str) -> bool:
        return await self._is_denied(self.grant_key(grant_id))

    async def _deny(self, key: str, expires_at: float) -> None:
        ttl = math.ceil(expires_at - self._clock())
        if ttl <= 0:
            return
        client = await self._provider.client()
        if client is None:
            raise StoreUnavailableError("redis unavailable")
        try:
            await client.set(key, "1", ex=ttl)
        except Exception as exc:
            self._provider.mark_down()
            raise StoreUnavailableError("redis write failed") from exc

    async def _is_denied(self, key: str) -> bool:
        client = await self._provider.client()
        if client is None:
            raise StoreUnavailableError("redis unavailable")
        try:
            return bool(await client.exists(key))
        except Exception as exc:
            self._provider.mark_down()
            raise StoreUnavailableError("redis read failed") from exc


def build_revocation_store(settings: Settings, provider: RedisProvider | None = None) -> RevocationStore:
    """`MemoryRevocationStore` for MCP_STORE=memory, otherwise Redis (the given provider or the shared one)."""
    if settings.MCP_STORE == "memory":
        return MemoryRevocationStore()
    return RedisRevocationStore(provider or get_redis_provider())


@lru_cache
def get_revocation_store() -> RevocationStore:
    """The process-wide deny-list. The revoke endpoint and the /mcp verifier must use this same instance (with the
    memory store a second instance would never see the first one's revocations)."""
    return build_revocation_store(settings)


# --- Verifier ---------------------------------------------------------------------------------------------------------


def _fail(reason: str, *, jti: str | None = None, sub: str | None = None) -> None:
    MCP_AUTH_FAILURES.labels(reason=reason).inc()
    logger.info("mcp auth refused reason=%s user=%s jti=%s", reason, sub or "-", jti or "-")


class VoltaTokenVerifier:
    """MCP SDK `TokenVerifier` for Volta MCP tokens. Never raises: every failure is `None` plus a counted reason.

    `fail_closed`: what to do when the deny-list cannot be read. Pass
    `settings.ENVIRONMENT.lower() == "production"` (refuse in production, allow with a warning elsewhere)."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]],
        revocations: RevocationStore,
        fail_closed: bool,
    ) -> None:
        self._session_factory = session_factory
        self._revocations = revocations
        self._fail_closed = fail_closed

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            return await self._verify(token)
        except Exception:  # a verifier must answer, never crash the transport
            logger.exception("mcp token verification failed unexpectedly")
            _fail("invalid")
            return None

    async def _verify(self, token: str) -> AccessToken | None:
        try:
            claims = decode_mcp_token(token)
        except InvalidMcpToken as exc:
            _fail(exc.reason)
            return None
        jti, sub, hid, gid = claims["jti"], claims["sub"], claims["hid"], claims.get("gid")

        deny_listed = await self._deny_listed(self._revocations.is_revoked, jti, jti=jti, sub=sub)
        if deny_listed is None:
            return None
        if not deny_listed and gid is not None:
            deny_listed = await self._deny_listed(self._revocations.is_grant_revoked, gid, jti=jti, sub=sub)
            if deny_listed is None:
                return None
        if deny_listed:
            _fail("revoked", jti=jti, sub=sub)
            return None

        user_id = uuid.UUID(sub)
        async with self._session_factory() as session:
            # The database is the record of truth for grants: a revoked grant is refused even if the deny-list entry
            # was lost (Redis eviction or flush, or a per-process memory store on another replica).
            if gid is not None and not await _grant_is_live(
                session, gid, user_id=user_id, household_id=hid, client_id=claims["cid"]
            ):
                _fail("revoked", jti=jti, sub=sub)
                return None
            user = await session.get(User, user_id)
            if user is None or not user.is_active:
                _fail("inactive_user", jti=jti, sub=sub)
                return None
            system = await OnboardingRepository(session).get_system_by_household(hid)
            if system is None or system.user_id != user_id or not system.is_complete:
                _fail("no_home", jti=jti, sub=sub)
                return None

        extra = {name: claims[name] for name in _OPTIONAL_CLAIMS if claims.get(name) is not None}
        return AccessToken(
            token=token,
            client_id=claims["cid"],
            scopes=sorted(claims["scope"].split(" ")),
            expires_at=int(claims["exp"]),
            resource=settings.MCP_PUBLIC_URL,
            subject=sub,
            claims={"hid": hid, "jti": jti, "iss": claims["iss"], "aud": claims["aud"], "cid": claims["cid"], **extra},
        )

    async def _deny_listed(
        self, check: Callable[[str], Awaitable[bool]], key: str, *, jti: str, sub: str
    ) -> bool | None:
        """True/False from the deny-list; None when the token must be refused because the store is down and the
        verifier fails closed (the refusal is already counted)."""
        try:
            return await check(key)
        except StoreUnavailableError:
            MCP_LEDGER_ERRORS.labels(operation="revocation").inc()
            if self._fail_closed:
                _fail("store_unavailable", jti=jti, sub=sub)
                return None
            logger.warning("mcp revocation store unavailable; accepting token without deny-list check jti=%s", jti)
            return False


async def _grant_is_live(
    session: AsyncSession, grant_id: str, *, user_id: uuid.UUID, household_id: str, client_id: str
) -> bool:
    """The grant exists, is not revoked, and is the one the token claims (same user, home and client)."""
    try:
        key = uuid.UUID(grant_id)
    except ValueError:
        return False
    grant = await session.get(McpOAuthGrant, key)
    return (
        grant is not None
        and grant.revoked_at is None
        and grant.user_id == user_id
        and grant.household_id == household_id
        and grant.client_id == client_id
    )


# --- Principal --------------------------------------------------------------------------------------------------------


def principal_from_access_token(token: AccessToken) -> Principal:
    """The `Principal` a verified token represents. Raises ValueError when required claims are missing."""
    claims = token.claims or {}
    hid, jti = claims.get("hid"), claims.get("jti")
    client_id = claims.get("cid") or token.client_id
    if not token.subject or not hid or not jti or not client_id:
        raise ValueError("access token is missing sub, hid, jti or cid")
    client_name, grant_id = claims.get("cnm"), claims.get("gid")
    return Principal(
        user_id=uuid.UUID(token.subject),
        household_id=str(hid),
        client_id=str(client_id),
        token_id=str(jti),
        scopes=frozenset(token.scopes),
        client_name=str(client_name) if client_name else None,
        grant_id=str(grant_id) if grant_id else None,
    )


def current_principal() -> Principal | None:
    """The caller of the current MCP request, or None when the request is unauthenticated."""
    token = get_access_token()
    if token is None:
        return None
    try:
        return principal_from_access_token(token)
    except ValueError:
        logger.error("authenticated MCP request without Volta claims; treating as unauthenticated")
        return None
