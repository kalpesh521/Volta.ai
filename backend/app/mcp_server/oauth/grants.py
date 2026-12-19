"""
Issuing and revoking tokens for an OAuth grant. Shared by the SDK provider (token endpoint, /revoke) and the app API
(the user deletes a connection), so there is one code path for "end this connection".
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone

from mcp.shared.auth import OAuthToken

from app.core.metrics import MCP_LEDGER_ERRORS, MCP_OAUTH_GRANT_REVOCATIONS
from app.mcp_server.auth import mint_grant_token
from app.mcp_server.contracts import RevocationStore, StoreUnavailableError
from app.mcp_server.oauth.config import OAuthConfig
from app.mcp_server.oauth.credentials import new_refresh_token, sha256_hex
from app.mcp_server.oauth.models import McpOAuthGrant, McpOAuthRefreshToken
from app.mcp_server.oauth.repository import OAuthRepository

logger = logging.getLogger("volta.mcp.oauth")

REVOKED_BY_USER = "user"  # the user deleted the connection in the app
REVOKED_BY_CLIENT = "client"  # the client called /revoke with a refresh token
REVOKED_ON_REUSE = "reuse"  # a used refresh token was presented again
REVOKED_LAPSED = "lapsed"  # every refresh token expired (maintenance sweep)


def utc_from_epoch(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


class GrantService:
    def __init__(
        self,
        repo: OAuthRepository,
        revocations: RevocationStore,
        config: OAuthConfig,
        *,
        clock: Callable[[], float],
    ) -> None:
        self._repo = repo
        self._revocations = revocations
        self._config = config
        self._clock = clock

    def now(self) -> datetime:
        return utc_from_epoch(self._clock())

    async def issue(
        self,
        grant: McpOAuthGrant,
        *,
        client_name: str | None,
        scopes: Sequence[str],
        with_refresh_token: bool,
        parent_id: uuid.UUID | None = None,
    ) -> OAuthToken:
        """A new access token for `scopes` (a subset of the grant's) and, when asked, a new refresh token."""
        now = self.now()
        minted = mint_grant_token(
            user_id=grant.user_id,
            household_id=grant.household_id,
            client_id=grant.client_id,
            client_name=client_name,
            grant_id=grant.id.hex,
            scopes=scopes,
            ttl_seconds=self._config.access_token_ttl_seconds,
            now=now,
        )
        refresh = await self._new_refresh_token(grant.id, parent_id, now) if with_refresh_token else None
        await self._repo.touch_grant(grant.id, now)
        return OAuthToken(
            access_token=minted.token,
            expires_in=self._config.access_token_ttl_seconds,
            scope=" ".join(minted.scopes),
            refresh_token=refresh,
        )

    async def revoke(self, grant_id: uuid.UUID, *, reason: str) -> bool:
        """End a connection: the grant and its refresh tokens in the database, and its gid on the deny-list so live
        access tokens stop at once. True when this call revoked it. A deny-list failure is logged and counted, not
        raised: the verifier also checks the grant row, so the access tokens are refused either way."""
        revoked = await self._repo.revoke_grant(grant_id, now=self.now(), reason=reason)
        await self._deny_access_tokens(grant_id)
        if revoked:
            MCP_OAUTH_GRANT_REVOCATIONS.labels(reason=reason).inc()
            logger.info("mcp oauth grant revoked gid=%s reason=%s", grant_id.hex, reason)
        return revoked

    async def _new_refresh_token(self, grant_id: uuid.UUID, parent_id: uuid.UUID | None, now: datetime) -> str:
        token = new_refresh_token()
        await self._repo.add_refresh_token(
            McpOAuthRefreshToken(
                grant_id=grant_id,
                token_hash=sha256_hex(token),
                parent_id=parent_id,
                expires_at=now + timedelta(seconds=self._config.refresh_token_ttl_seconds),
                created_at=now,
            )
        )
        return token

    async def _deny_access_tokens(self, grant_id: uuid.UUID) -> None:
        try:
            await self._revocations.revoke_grant(
                grant_id.hex, expires_at=self._clock() + self._config.access_token_deny_seconds
            )
        except StoreUnavailableError:
            MCP_LEDGER_ERRORS.labels(operation="revocation").inc()
            logger.error("mcp oauth grant deny-list write failed gid=%s (database revocation still applies)", grant_id.hex)
