"""
`VoltaOAuthProvider`: the MCP SDK's `OAuthAuthorizationServerProvider` for Volta.

The SDK's handlers (`mcp.server.auth.handlers.*`) own the HTTP protocol and already enforce: PKCE S256 at /token
(verifier vs stored challenge), exact redirect_uri match against the registered list at /authorize and the same
redirect_uri at /token, the code's client binding and expiry, client authentication (secret compared in constant
time; `none` for public clients), requested scopes within the client's registered scopes, refresh-token client binding
and expiry, and scope narrowing on refresh. This provider adds what Volta needs on top:

* registration policy: redirect URI rules (`redirects.py`), supported grant types and auth methods, scopes clamped to
  Volta's, a sanitised name; no client secret is stored (it is derived from the client id, `credentials.KeyedHasher`);
* /authorize: the RFC 8707 resource must be this MCP server, the PKCE challenge must look like S256, and the request is
  parked for the consent page in the Volta app (the user signs in there and picks ONE home);
* codes are single use (atomic take) and bound to client, redirect URI, challenge, scopes, resource, user and home;
* refresh tokens rotate on every use; presenting a used one again revokes the whole grant (reuse detection);
* /revoke: a refresh token ends its grant; an access token is deny-listed for the rest of its life;
* access tokens are verified by the same `VoltaTokenVerifier` that guards /mcp.
"""
from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    RegistrationError,
    TokenError,
    TokenVerifier,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.metrics import (
    MCP_LEDGER_ERRORS,
    MCP_OAUTH_REFRESH_REUSE,
    MCP_OAUTH_REGISTRATIONS,
    MCP_OAUTH_TOKEN_GRANTS,
    MCP_TOKENS,
)
from app.mcp_server.contracts import RevocationStore, StoreUnavailableError
from app.mcp_server.oauth.config import OAuthConfig
from app.mcp_server.oauth.credentials import KeyedHasher, looks_like_refresh_token, new_request_id, sha256_hex
from app.mcp_server.oauth.grants import REVOKED_BY_CLIENT, REVOKED_ON_REUSE, GrantService, utc_from_epoch
from app.mcp_server.oauth.models import CLIENT_ID_MAX, CLIENT_NAME_MAX, URI_MAX, McpOAuthClient, McpOAuthGrant
from app.mcp_server.oauth.redirects import RedirectUriRejected, validate_redirect_uris
from app.mcp_server.oauth.repository import OAuthRepository, as_utc
from app.mcp_server.oauth.scopes import DEFAULT_CLIENT_SCOPES, SCOPE_CATALOGUE, ordered
from app.mcp_server.oauth.state import OAuthStateStore, PendingAuthorization

logger = logging.getLogger("volta.mcp.oauth")

SessionScope = Callable[[], AbstractAsyncContextManager[AsyncSession]]

SUPPORTED_GRANT_TYPES = frozenset({"authorization_code", "refresh_token"})
SUPPORTED_AUTH_METHODS = frozenset({"none", "client_secret_post", "client_secret_basic"})
STATE_MAX_LENGTH = 2048
_S256_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # base64url(SHA-256), no padding (RFC 7636 §4.2)


class VoltaAuthorizationCode(AuthorizationCode):
    user_id: str
    household_id: str


class VoltaRefreshToken(RefreshToken):
    token_id: uuid.UUID
    grant_id: uuid.UUID
    client_name: str | None = None


class VoltaOAuthProvider:
    def __init__(
        self,
        *,
        session_scope: SessionScope,
        state: OAuthStateStore,
        revocations: RevocationStore,
        verifier: TokenVerifier,
        config: OAuthConfig,
        hasher: KeyedHasher,
        clock: Callable[[], float],
        client_ip: Callable[[], str | None],
    ) -> None:
        self._session_scope = session_scope
        self._state = state
        self._revocations = revocations
        self._verifier = verifier
        self._config = config
        self._hasher = hasher
        self._clock = clock
        self._client_ip = client_ip

    # --- clients ------------------------------------------------------------------------------------------------------

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        if not client_id or len(client_id) > CLIENT_ID_MAX:
            return None
        async with self._session_scope() as session:
            row = await OAuthRepository(session).get_client(client_id)
        return self._client_information(row) if row is not None else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        try:
            row = self._client_row(client_info)
        except RegistrationError as exc:
            MCP_OAUTH_REGISTRATIONS.labels(outcome="rejected").inc()
            logger.info("mcp oauth registration rejected: %s", exc.error_description)
            raise
        async with self._session_scope() as session:
            await OAuthRepository(session).add_client(row)
        # The SDK returns this same object to the client: echo what was actually registered.
        client_info.scope = row.scope
        client_info.client_secret = self._secret_for(row)
        MCP_OAUTH_REGISTRATIONS.labels(outcome="registered").inc()
        logger.info("mcp oauth client registered client_id=%s name=%r", row.client_id, row.client_name)

    # --- authorization ------------------------------------------------------------------------------------------------

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if params.resource and not self._config.is_our_resource(params.resource):
            raise AuthorizeError("invalid_target", "resource must be this MCP server")
        if not _S256_CHALLENGE_RE.fullmatch(params.code_challenge):
            raise AuthorizeError("invalid_request", "code_challenge must be an S256 PKCE challenge")
        if params.state is not None and len(params.state) > STATE_MAX_LENGTH:
            raise AuthorizeError("invalid_request", "state is too long")
        scopes = _requested_scopes(client, params.scopes)
        if not scopes:
            raise AuthorizeError("invalid_scope", "no Volta scope was requested")

        request = PendingAuthorization(
            request_id=new_request_id(),
            client_id=client.client_id,
            redirect_uri=str(params.redirect_uri),
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            code_challenge=params.code_challenge,
            scopes=tuple(scopes),
            state=params.state,
            resource=self._config.resource_url,
            expires_at=self._clock() + self._config.auth_request_ttl_seconds,
        )
        try:
            await self._state.save_request(request)
        except StoreUnavailableError as exc:
            MCP_LEDGER_ERRORS.labels(operation="oauth_state").inc()
            raise AuthorizeError("temporarily_unavailable", "sign-in is temporarily unavailable") from exc
        await self._touch_client(client.client_id)
        return self._config.consent_url(request.request_id)

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> VoltaAuthorizationCode | None:
        try:
            issued = await self._state.take_code(sha256_hex(authorization_code))
        except StoreUnavailableError:
            MCP_LEDGER_ERRORS.labels(operation="oauth_state").inc()
            logger.error("mcp oauth code lookup failed: store unavailable")
            return None
        if issued is None or issued.client_id != client.client_id:
            return None
        return VoltaAuthorizationCode(
            code=authorization_code,
            scopes=list(issued.scopes),
            expires_at=issued.expires_at,
            client_id=issued.client_id,
            code_challenge=issued.code_challenge,
            redirect_uri=AnyUrl(issued.redirect_uri),
            redirect_uri_provided_explicitly=issued.redirect_uri_provided_explicitly,
            resource=issued.resource,
            subject=issued.user_id,
            user_id=issued.user_id,
            household_id=issued.household_id,
        )

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: VoltaAuthorizationCode
    ) -> OAuthToken:
        async with self._session_scope() as session:
            repo, grants = self._services(session)
            grant = await self._grant_for(repo, client.client_id, authorization_code)
            token = await grants.issue(
                grant,
                client_name=client.client_name,
                scopes=authorization_code.scopes,
                with_refresh_token="refresh_token" in client.grant_types,
            )
            await repo.touch_client(client.client_id, grants.now())
        MCP_OAUTH_TOKEN_GRANTS.labels(grant_type="authorization_code").inc()
        logger.info("mcp oauth code exchanged client_id=%s gid=%s", client.client_id, grant.id.hex)
        return token

    # --- refresh ------------------------------------------------------------------------------------------------------

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> VoltaRefreshToken | None:
        if not looks_like_refresh_token(refresh_token):
            return None
        async with self._session_scope() as session:
            repo, grants = self._services(session)
            found = await repo.find_refresh_token(sha256_hex(refresh_token))
            if found is None:
                return None
            row, grant = found
            if row.used_at is not None:
                await self._on_reuse(grants, grant)
                return None
            expires_at = as_utc(row.expires_at)
            if row.revoked_at is not None or not grant.is_active or expires_at <= grants.now():
                return None
            client_row = await repo.get_client(grant.client_id)
        return VoltaRefreshToken(
            token=refresh_token,
            client_id=grant.client_id,
            scopes=grant.scope_list,
            expires_at=int(expires_at.timestamp()),
            resource=self._config.resource_url,
            subject=str(grant.user_id),
            token_id=row.id,
            grant_id=grant.id,
            client_name=client_row.client_name if client_row is not None else None,
        )

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: VoltaRefreshToken, scopes: list[str]
    ) -> OAuthToken:
        # The session scope commits on a clean exit, so a reuse revocation is committed before the error is raised.
        async with self._session_scope() as session:
            token = await self._rotate(session, refresh_token, scopes)
        if token is None:
            raise TokenError("invalid_grant", "refresh token is no longer valid")
        MCP_OAUTH_TOKEN_GRANTS.labels(grant_type="refresh_token").inc()
        return token

    # --- access tokens and revocation ---------------------------------------------------------------------------------

    async def load_access_token(self, token: str) -> AccessToken | None:
        if looks_like_refresh_token(token):
            return None  # /revoke tries both loaders; do not count a refresh token as a failed access token
        return await self._verifier.verify_token(token)

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        if isinstance(token, VoltaRefreshToken):
            async with self._session_scope() as session:
                _, grants = self._services(session)
                await grants.revoke(token.grant_id, reason=REVOKED_BY_CLIENT)
            return
        await self._deny_access_token(token)

    # --- helpers ------------------------------------------------------------------------------------------------------

    def _services(self, session: AsyncSession) -> tuple[OAuthRepository, GrantService]:
        repo = OAuthRepository(session)
        return repo, GrantService(repo, self._revocations, self._config, clock=self._clock)

    def _now(self) -> datetime:
        return utc_from_epoch(self._clock())

    def _secret_for(self, row: McpOAuthClient) -> str | None:
        return None if row.token_endpoint_auth_method == "none" else self._hasher.client_secret(row.client_id)

    def _client_information(self, row: McpOAuthClient) -> OAuthClientInformationFull:
        secret = self._secret_for(row)
        return OAuthClientInformationFull(
            client_id=row.client_id,
            client_id_issued_at=int(as_utc(row.created_at).timestamp()) if row.created_at else None,
            client_secret=secret,
            client_secret_expires_at=0 if secret else None,
            client_name=row.client_name,
            client_uri=row.client_uri,
            redirect_uris=row.redirect_uris,
            grant_types=row.grant_types,
            response_types=["code"],
            scope=row.scope,
            token_endpoint_auth_method=row.token_endpoint_auth_method,
        )

    def _client_row(self, info: OAuthClientInformationFull) -> McpOAuthClient:
        redirect_uris = [str(uri) for uri in info.redirect_uris or []]
        try:
            validate_redirect_uris(redirect_uris)
        except RedirectUriRejected as exc:
            raise RegistrationError("invalid_redirect_uri", str(exc)) from exc
        unsupported = set(info.grant_types) - SUPPORTED_GRANT_TYPES
        if unsupported:
            raise RegistrationError("invalid_client_metadata", f"unsupported grant_types: {', '.join(sorted(unsupported))}")
        method = info.token_endpoint_auth_method or "client_secret_post"
        if method not in SUPPORTED_AUTH_METHODS:
            raise RegistrationError("invalid_client_metadata", f"unsupported token_endpoint_auth_method: {method}")
        name = (info.client_name or "").strip() or None
        if name is not None and len(name) > CLIENT_NAME_MAX:
            raise RegistrationError("invalid_client_metadata", f"client_name must be at most {CLIENT_NAME_MAX} characters")
        client_uri = str(info.client_uri) if info.client_uri else None
        if client_uri is not None and len(client_uri) > URI_MAX:
            raise RegistrationError("invalid_client_metadata", "client_uri is too long")
        ip = self._client_ip()
        return McpOAuthClient(
            client_id=info.client_id,
            client_name=name,
            client_uri=client_uri,
            redirect_uris=redirect_uris,
            grant_types=sorted(set(info.grant_types)),
            scope=" ".join(_clamped_scopes(info.scope)),
            token_endpoint_auth_method=method,
            created_at=self._now(),
            registered_ip_hash=self._hasher.ip_hash(ip) if ip else None,
        )

    async def _grant_for(
        self, repo: OAuthRepository, client_id: str, code: VoltaAuthorizationCode
    ) -> McpOAuthGrant:
        """The connection for (user, home, client): the active one, re-scoped to what the user just approved, or new."""
        user_id = uuid.UUID(code.user_id)
        scopes = " ".join(sorted(code.scopes))
        grant = await repo.find_active_grant(user_id=user_id, household_id=code.household_id, client_id=client_id)
        if grant is not None:
            grant.scopes = scopes
            return grant
        grant = McpOAuthGrant(
            user_id=user_id, household_id=code.household_id, client_id=client_id, scopes=scopes, created_at=self._now()
        )
        await repo.add_grant(grant)
        return grant

    async def _rotate(
        self, session: AsyncSession, refresh_token: VoltaRefreshToken, scopes: list[str]
    ) -> OAuthToken | None:
        repo, grants = self._services(session)
        grant = await repo.get_grant(refresh_token.grant_id)
        if grant is None or not grant.is_active:
            return None
        if not await repo.mark_refresh_token_used(refresh_token.token_id, grants.now()):
            await self._on_reuse(grants, grant)  # lost a race with another exchange of the same token: a replay
            return None
        token = await grants.issue(
            grant,
            client_name=refresh_token.client_name,
            scopes=scopes,
            with_refresh_token=True,
            parent_id=refresh_token.token_id,
        )
        await repo.touch_client(grant.client_id, grants.now())
        return token

    async def _on_reuse(self, grants: GrantService, grant: McpOAuthGrant) -> None:
        if not grant.is_active:
            return
        MCP_OAUTH_REFRESH_REUSE.inc()
        logger.warning("mcp oauth refresh token reuse: revoking grant gid=%s client_id=%s", grant.id.hex, grant.client_id)
        await grants.revoke(grant.id, reason=REVOKED_ON_REUSE)

    async def _deny_access_token(self, token: AccessToken) -> None:
        jti = (token.claims or {}).get("jti")
        if not jti or token.expires_at is None:
            return
        try:
            await self._revocations.revoke(str(jti), expires_at=float(token.expires_at) + self._config.jwt_leeway_seconds)
        except StoreUnavailableError:
            MCP_LEDGER_ERRORS.labels(operation="revocation").inc()
            logger.error("mcp oauth access token revoke failed: store unavailable jti=%s", jti)
            return
        MCP_TOKENS.labels(event="revoked").inc()

    async def _touch_client(self, client_id: str) -> None:
        async with self._session_scope() as session:
            await OAuthRepository(session).touch_client(client_id, self._now())


def _clamped_scopes(scope: str | None) -> list[str]:
    """The scopes the client may request, limited to Volta's; all of them when it named none of Volta's (what it
    actually gets is narrowed at /authorize and by the user on the consent page)."""
    return ordered((scope or "").split()) or ordered(SCOPE_CATALOGUE)


def _requested_scopes(client: OAuthClientInformationFull, requested: list[str] | None) -> list[str]:
    """What /authorize asks for (the SDK already checked it is within the client's scopes); when nothing was asked,
    the client's read scopes, else everything it registered for. Only Volta scopes survive."""
    registered = ordered((client.scope or "").split())
    if requested:
        return [scope for scope in ordered(requested) if scope in SCOPE_CATALOGUE and scope in registered]
    defaults = [scope for scope in registered if scope in DEFAULT_CLIENT_SCOPES]
    return defaults or registered
