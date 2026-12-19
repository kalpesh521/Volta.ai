"""
The user's side of the OAuth flow, behind the normal Volta login: read a pending sign-in request, approve it for ONE
of their homes with the scopes they choose, or deny it; list and delete their connections.

A consent request is bound to the first signed-in user who opens it; to anyone else it does not exist. Approve and
deny consume the request atomically, so only one decision ever counts. Approval mints a single-use authorization code
bound to the request's client, redirect URI, PKCE challenge and resource, plus the user, the home and the chosen
scopes; the redirect carries `code`, `state` and `iss` (RFC 9207).
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TypeVar

from mcp.server.auth.provider import construct_redirect_uri
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.metrics import MCP_LEDGER_ERRORS, MCP_OAUTH_AUTHORIZATIONS
from app.mcp_server.auth import McpHomeNotFoundError, McpStoreUnavailableError
from app.mcp_server.contracts import RevocationStore, StoreUnavailableError
from app.mcp_server.oauth.config import OAuthConfig
from app.mcp_server.oauth.credentials import is_request_id, new_authorization_code, sha256_hex
from app.mcp_server.oauth.errors import (
    ConnectionNotFoundError,
    ConsentRequestDecidedError,
    ConsentRequestNotFoundError,
    InvalidConsentScopesError,
)
from app.mcp_server.oauth.grants import REVOKED_BY_USER, GrantService, utc_from_epoch
from app.mcp_server.oauth.models import McpOAuthClient, McpOAuthGrant
from app.mcp_server.oauth.repository import OAuthRepository, as_utc
from app.mcp_server.oauth.scopes import ordered
from app.mcp_server.oauth.state import IssuedCode, OAuthStateStore, PendingAuthorization
from app.models.user import User
from app.modules.onboarding.models import SolarSystem
from app.modules.onboarding.repository import OnboardingRepository

logger = logging.getLogger("volta.mcp.oauth")
T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class ConsentView:
    request: PendingAuthorization
    client: McpOAuthClient
    homes: list[SolarSystem]


@dataclass(frozen=True, slots=True)
class ConnectionView:
    grant: McpOAuthGrant
    client: McpOAuthClient
    home: SolarSystem | None
    expires_at: datetime | None


def home_label(system: SolarSystem) -> str:
    """How a home is named to the user, e.g. "Off-grid · Jalgaon" (homes have no user-given name)."""
    location = (system.location or "").strip()
    return f"{system.system_type} · {location}" if location else f"{system.system_type} home"


class ConsentService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        state: OAuthStateStore,
        revocations: RevocationStore,
        config: OAuthConfig,
        clock: Callable[[], float],
    ) -> None:
        self._repo = OAuthRepository(session)
        self._homes = OnboardingRepository(session)
        self._state = state
        self._config = config
        self._clock = clock
        self._grants = GrantService(self._repo, revocations, config, clock=clock)

    # --- consent ------------------------------------------------------------------------------------------------------

    async def view(self, request_id: str, user: User) -> ConsentView:
        request = await self._held_request(request_id, user)
        client = await self._client_of(request)
        return ConsentView(request=request, client=client, homes=await self._completed_homes(user))

    async def approve(self, request_id: str, user: User, *, household_id: str, scopes: Sequence[str]) -> str:
        request = await self._held_request(request_id, user)
        chosen = _chosen_scopes(request, scopes)
        home = await self._completed_home(user, household_id)
        await self._client_of(request)
        consumed = await self._consume(request_id)

        code = new_authorization_code()
        issued = IssuedCode(
            client_id=consumed.client_id,
            redirect_uri=consumed.redirect_uri,
            redirect_uri_provided_explicitly=consumed.redirect_uri_provided_explicitly,
            code_challenge=consumed.code_challenge,
            scopes=tuple(chosen),
            resource=consumed.resource,
            user_id=str(user.id),
            household_id=home.household_id,
            expires_at=self._clock() + self._config.auth_code_ttl_seconds,
        )
        await self._store(self._state.save_code(sha256_hex(code), issued))
        MCP_OAUTH_AUTHORIZATIONS.labels(decision="approved").inc()
        logger.info(
            "mcp oauth approved user=%s client_id=%s home=%s scopes=%s",
            user.id, consumed.client_id, home.household_id, ",".join(chosen),
        )
        return construct_redirect_uri(consumed.redirect_uri, code=code, state=consumed.state, iss=self._config.issuer_url)

    async def deny(self, request_id: str, user: User) -> str:
        await self._held_request(request_id, user)
        consumed = await self._consume(request_id)
        MCP_OAUTH_AUTHORIZATIONS.labels(decision="denied").inc()
        logger.info("mcp oauth denied user=%s client_id=%s", user.id, consumed.client_id)
        return construct_redirect_uri(
            consumed.redirect_uri,
            error="access_denied",
            error_description="The user denied the request.",
            state=consumed.state,
            iss=self._config.issuer_url,
        )

    # --- connections --------------------------------------------------------------------------------------------------

    async def connections(self, user: User) -> list[ConnectionView]:
        now = utc_from_epoch(self._clock())
        recent = now - timedelta(seconds=self._config.access_token_ttl_seconds)
        homes = {system.household_id: system for system in await self._homes.list_systems_by_user(user.id)}
        views = []
        for row in await self._repo.list_active_connections(user.id, now=now):
            last_activity = as_utc(row.grant.last_used_at or row.grant.created_at)
            # A grant without a live refresh token is over once its last access token has expired.
            if row.refresh_expires_at is None and (last_activity is None or last_activity <= recent):
                continue
            views.append(
                ConnectionView(
                    grant=row.grant,
                    client=row.client,
                    home=homes.get(row.grant.household_id),
                    expires_at=row.refresh_expires_at,
                )
            )
        return views

    async def disconnect(self, user: User, grant_id: str) -> None:
        try:
            key = uuid.UUID(grant_id)
        except ValueError as exc:
            raise ConnectionNotFoundError() from exc
        grant = await self._repo.get_grant(key)
        if grant is None or grant.user_id != user.id or not grant.is_active:
            raise ConnectionNotFoundError()
        await self._grants.revoke(grant.id, reason=REVOKED_BY_USER)

    # --- helpers ------------------------------------------------------------------------------------------------------

    async def _held_request(self, request_id: str, user: User) -> PendingAuthorization:
        """The live request, bound to `user` (claimed now if nobody holds it yet)."""
        if not is_request_id(request_id):
            raise ConsentRequestNotFoundError()
        request = await self._store(self._state.load_request(request_id))
        if request is None:
            if await self._store(self._state.is_decided(request_id)):
                raise ConsentRequestDecidedError()
            raise ConsentRequestNotFoundError()
        if not await self._store(self._state.claim_request(request_id, str(user.id))):
            raise ConsentRequestNotFoundError()
        return request

    async def _consume(self, request_id: str) -> PendingAuthorization:
        consumed = await self._store(self._state.consume_request(request_id))
        if consumed is None:  # another decision won the race, or the request expired just now
            if await self._store(self._state.is_decided(request_id)):
                raise ConsentRequestDecidedError()
            raise ConsentRequestNotFoundError()
        return consumed

    async def _client_of(self, request: PendingAuthorization) -> McpOAuthClient:
        client = await self._repo.get_client(request.client_id)
        if client is None:  # deleted by the sweep while the request waited
            raise ConsentRequestNotFoundError()
        return client

    async def _completed_homes(self, user: User) -> list[SolarSystem]:
        return [system for system in await self._homes.list_systems_by_user(user.id) if system.is_complete]

    async def _completed_home(self, user: User, household_id: str) -> SolarSystem:
        system = await self._homes.get_system_by_household((household_id or "").strip())
        if system is None or system.user_id != user.id or not system.is_complete:
            raise McpHomeNotFoundError()
        return system

    @staticmethod
    async def _store(operation: Awaitable[T]) -> T:
        try:
            return await operation
        except StoreUnavailableError as exc:
            MCP_LEDGER_ERRORS.labels(operation="oauth_state").inc()
            raise McpStoreUnavailableError("Sign-in is temporarily unavailable. Try again shortly.") from exc


def _chosen_scopes(request: PendingAuthorization, scopes: Sequence[str]) -> list[str]:
    chosen = set(scopes)
    if not chosen:
        raise InvalidConsentScopesError("Choose at least one permission.")
    beyond = chosen - set(request.scopes)
    if beyond:
        raise InvalidConsentScopesError(f"Not requested by this app: {', '.join(sorted(beyond))}")
    return ordered(chosen)
