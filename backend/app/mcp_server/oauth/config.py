"""The OAuth server's settings as one immutable value, read once from `Settings` (so tests can build their own)."""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

from app.core.config import Settings

CONSENT_PATH = "/oauth/consent"


def _without_trailing_slash(url: str) -> str:
    return url.rstrip("/")


@dataclass(frozen=True, slots=True)
class OAuthConfig:
    issuer_url: str
    resource_url: str  # MCP_PUBLIC_URL: the only RFC 8707 resource tokens are issued for
    frontend_url: str
    access_token_ttl_seconds: int
    refresh_token_ttl_seconds: int
    auth_code_ttl_seconds: int
    auth_request_ttl_seconds: int
    client_idle_seconds: int
    jwt_leeway_seconds: int

    @classmethod
    def from_settings(cls, settings: Settings) -> OAuthConfig:
        day = 86_400
        return cls(
            issuer_url=_without_trailing_slash(settings.MCP_ISSUER_URL),
            resource_url=settings.MCP_PUBLIC_URL,
            frontend_url=_without_trailing_slash(settings.FRONTEND_URL),
            access_token_ttl_seconds=settings.MCP_ACCESS_TOKEN_TTL_SECONDS,
            refresh_token_ttl_seconds=settings.MCP_REFRESH_TOKEN_TTL_DAYS * day,
            auth_code_ttl_seconds=settings.MCP_AUTH_CODE_TTL_SECONDS,
            auth_request_ttl_seconds=settings.MCP_AUTH_REQUEST_TTL_SECONDS,
            client_idle_seconds=settings.MCP_OAUTH_CLIENT_IDLE_DAYS * day,
            jwt_leeway_seconds=settings.JWT_LEEWAY_SECONDS,
        )

    def consent_url(self, request_id: str) -> str:
        return f"{self.frontend_url}{CONSENT_PATH}?request={quote(request_id, safe='')}"

    def is_our_resource(self, resource: str) -> bool:
        """RFC 8707 resource match, tolerant of a trailing slash on either side."""
        return _without_trailing_slash(resource) == _without_trailing_slash(self.resource_url)

    @property
    def access_token_deny_seconds(self) -> int:
        """How long a revoked grant must stay on the deny-list: an access token's life plus the decode leeway."""
        return self.access_token_ttl_seconds + self.jwt_leeway_seconds
