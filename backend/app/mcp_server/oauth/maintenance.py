"""
Housekeeping for the MCP OAuth server. Run it periodically (the docker-compose maintenance loop runs it hourly):

    python -m app.mcp_server.oauth.maintenance

1. Refresh tokens past their expiry are deleted (used ones are kept until then, for reuse detection).
2. Active grants left with no refresh token, and older than an access token's life, are revoked as `lapsed`, so the
   connections list and the verifier agree that they are over.
3. Clients with no active grant and unused for MCP_OAUTH_CLIENT_IDLE_DAYS are deleted (with their old grants).

Consent requests and authorization codes need no sweep: they expire by TTL in the state store.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging_config import configure_logging
from app.mcp_server.auth import get_revocation_store
from app.mcp_server.contracts import RevocationStore
from app.mcp_server.oauth.config import OAuthConfig
from app.mcp_server.oauth.grants import REVOKED_LAPSED, GrantService
from app.mcp_server.oauth.repository import OAuthRepository

logger = logging.getLogger("volta.mcp.oauth.maintenance")


@dataclass(frozen=True)
class OAuthSweepResult:
    expired_refresh_tokens: int
    lapsed_grants: int
    deleted_clients: int


async def sweep(
    session: AsyncSession, *, config: OAuthConfig, revocations: RevocationStore, clock: Callable[[], float]
) -> OAuthSweepResult:
    repo = OAuthRepository(session)
    grants = GrantService(repo, revocations, config, clock=clock)
    now = grants.now()
    expired = await repo.delete_expired_refresh_tokens(now)
    lapsed = await repo.lapsed_grant_ids(issued_before=now - timedelta(seconds=config.access_token_ttl_seconds))
    for grant_id in lapsed:
        await grants.revoke(grant_id, reason=REVOKED_LAPSED)
    deleted = await repo.delete_idle_clients(idle_before=now - timedelta(seconds=config.client_idle_seconds))
    await session.flush()
    return OAuthSweepResult(expired_refresh_tokens=expired, lapsed_grants=len(lapsed), deleted_clients=deleted)


async def _run() -> OAuthSweepResult:
    async with AsyncSessionLocal() as session:
        result = await sweep(
            session, config=OAuthConfig.from_settings(settings), revocations=get_revocation_store(), clock=time.time
        )
        await session.commit()
        return result


def main() -> None:
    configure_logging(settings.LOG_LEVEL, json_logs=settings.LOG_JSON)
    result = asyncio.run(_run())
    logger.info(
        "mcp oauth maintenance expired_refresh_tokens=%d lapsed_grants=%d deleted_clients=%d",
        result.expired_refresh_tokens, result.lapsed_grants, result.deleted_clients,
    )


if __name__ == "__main__":
    main()
