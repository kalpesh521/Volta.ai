"""Database access for OAuth clients, grants and refresh tokens. Only `flush()`es; the caller's scope commits."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import and_, delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp_server.oauth.models import McpOAuthClient, McpOAuthGrant, McpOAuthRefreshToken


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes for timezone-aware columns; every value here is UTC."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


@dataclass(frozen=True, slots=True)
class ConnectionRow:
    grant: McpOAuthGrant
    client: McpOAuthClient
    refresh_expires_at: datetime | None  # latest expiry among the grant's live refresh tokens


class OAuthRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # --- clients ------------------------------------------------------------------------------------------------------

    async def add_client(self, client: McpOAuthClient) -> None:
        self._session.add(client)
        await self._session.flush()

    async def get_client(self, client_id: str) -> McpOAuthClient | None:
        return await self._session.get(McpOAuthClient, client_id)

    async def touch_client(self, client_id: str, now: datetime) -> None:
        await self._session.execute(
            update(McpOAuthClient).where(McpOAuthClient.client_id == client_id).values(last_used_at=now)
        )

    # --- grants -------------------------------------------------------------------------------------------------------

    async def get_grant(self, grant_id: uuid.UUID) -> McpOAuthGrant | None:
        return await self._session.get(McpOAuthGrant, grant_id)

    async def find_active_grant(self, *, user_id: uuid.UUID, household_id: str, client_id: str) -> McpOAuthGrant | None:
        return await self._session.scalar(
            select(McpOAuthGrant)
            .where(
                McpOAuthGrant.user_id == user_id,
                McpOAuthGrant.household_id == household_id,
                McpOAuthGrant.client_id == client_id,
                McpOAuthGrant.revoked_at.is_(None),
            )
            .order_by(McpOAuthGrant.created_at.desc())
            .limit(1)
        )

    async def add_grant(self, grant: McpOAuthGrant) -> None:
        self._session.add(grant)
        await self._session.flush()

    async def touch_grant(self, grant_id: uuid.UUID, now: datetime) -> None:
        await self._session.execute(update(McpOAuthGrant).where(McpOAuthGrant.id == grant_id).values(last_used_at=now))

    async def revoke_grant(self, grant_id: uuid.UUID, *, now: datetime, reason: str) -> bool:
        """Revoke the grant and every refresh token of it. True when this call revoked it (False: already revoked)."""
        changed = await self._session.execute(
            update(McpOAuthGrant)
            .where(McpOAuthGrant.id == grant_id, McpOAuthGrant.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason=reason)
        )
        await self._session.execute(
            update(McpOAuthRefreshToken)
            .where(McpOAuthRefreshToken.grant_id == grant_id, McpOAuthRefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await self._session.flush()
        return changed.rowcount == 1

    async def list_active_connections(self, user_id: uuid.UUID, *, now: datetime) -> list[ConnectionRow]:
        live_expiry = (
            select(func.max(McpOAuthRefreshToken.expires_at))
            .where(
                McpOAuthRefreshToken.grant_id == McpOAuthGrant.id,
                McpOAuthRefreshToken.used_at.is_(None),
                McpOAuthRefreshToken.revoked_at.is_(None),
                McpOAuthRefreshToken.expires_at > now,
            )
            .scalar_subquery()
        )
        rows = await self._session.execute(
            select(McpOAuthGrant, McpOAuthClient, live_expiry)
            .join(McpOAuthClient, McpOAuthClient.client_id == McpOAuthGrant.client_id)
            .where(McpOAuthGrant.user_id == user_id, McpOAuthGrant.revoked_at.is_(None))
            .order_by(McpOAuthGrant.created_at.desc())
        )
        return [ConnectionRow(grant=g, client=c, refresh_expires_at=as_utc(e)) for g, c, e in rows.all()]

    # --- refresh tokens -----------------------------------------------------------------------------------------------

    async def add_refresh_token(self, token: McpOAuthRefreshToken) -> None:
        self._session.add(token)
        await self._session.flush()

    async def find_refresh_token(self, token_hash: str) -> tuple[McpOAuthRefreshToken, McpOAuthGrant] | None:
        row = (
            await self._session.execute(
                select(McpOAuthRefreshToken, McpOAuthGrant)
                .join(McpOAuthGrant, McpOAuthGrant.id == McpOAuthRefreshToken.grant_id)
                .where(McpOAuthRefreshToken.token_hash == token_hash)
            )
        ).first()
        return (row[0], row[1]) if row is not None else None

    async def mark_refresh_token_used(self, token_id: uuid.UUID, now: datetime) -> bool:
        """Atomically mark a live token used. False when it was already used or revoked (a replay or a race)."""
        changed = await self._session.execute(
            update(McpOAuthRefreshToken)
            .where(
                McpOAuthRefreshToken.id == token_id,
                McpOAuthRefreshToken.used_at.is_(None),
                McpOAuthRefreshToken.revoked_at.is_(None),
            )
            .values(used_at=now)
        )
        return changed.rowcount == 1

    # --- maintenance --------------------------------------------------------------------------------------------------

    async def delete_expired_refresh_tokens(self, now: datetime) -> int:
        result = await self._session.execute(
            delete(McpOAuthRefreshToken).where(McpOAuthRefreshToken.expires_at <= now)
        )
        return result.rowcount or 0

    async def lapsed_grant_ids(self, *, issued_before: datetime) -> list[uuid.UUID]:
        """Active grants created before `issued_before` that have no refresh token left (every one expired)."""
        has_token = exists().where(McpOAuthRefreshToken.grant_id == McpOAuthGrant.id)
        rows = await self._session.scalars(
            select(McpOAuthGrant.id).where(
                McpOAuthGrant.revoked_at.is_(None),
                McpOAuthGrant.created_at < issued_before,
                ~has_token,
            )
        )
        return list(rows)

    async def delete_idle_clients(self, *, idle_before: datetime) -> int:
        """Delete clients without an active grant that were not used since `idle_before` (cascades their grants)."""
        has_active_grant = exists().where(
            and_(McpOAuthGrant.client_id == McpOAuthClient.client_id, McpOAuthGrant.revoked_at.is_(None))
        )
        last_seen = func.coalesce(McpOAuthClient.last_used_at, McpOAuthClient.created_at)
        idle = select(McpOAuthClient.client_id).where(last_seen < idle_before, ~has_active_grant)
        client_ids = list(await self._session.scalars(idle))
        if not client_ids:
            return 0
        # Deleted explicitly, child rows first: SQLite (tests) does not enforce ON DELETE CASCADE by default.
        grant_ids = select(McpOAuthGrant.id).where(McpOAuthGrant.client_id.in_(client_ids))
        await self._session.execute(delete(McpOAuthRefreshToken).where(McpOAuthRefreshToken.grant_id.in_(grant_ids)))
        await self._session.execute(delete(McpOAuthGrant).where(McpOAuthGrant.client_id.in_(client_ids)))
        await self._session.execute(delete(McpOAuthClient).where(McpOAuthClient.client_id.in_(client_ids)))
        return len(client_ids)
