"""
The MCP tool-call audit: what one call looks like on record, where it is written, how it is read back and how long it is kept.

Every MCP tool call, whatever its outcome, becomes one `ToolCallRecord`, written to `mcp_tool_calls` (`audit_models.py`) by a
`ToolCallAuditWriter`. `lifecycle.py` builds the record and calls the writer; this module knows nothing about spans or tools.

Privacy: a record never holds the call's arguments. It holds their sorted key names and a SHA-256 digest of their canonical
JSON, enough to tell two calls with the same arguments apart from two with different ones, and to check a suspected value
against the digest, but not to read a search query or a device request back. Token secrets are never seen here: only the
token id (jti).

Own transaction: `SqlToolCallAuditWriter` opens its own session through the scope it is given, so a record survives when the
tool's own transaction rolls back (a failed proposal, an unexpected error). In production that scope is a fresh session per
record.

Retention: `purge_expired_tool_calls` deletes rows older than `MCP_AUDIT_RETENTION_DAYS`, in batches; the platform maintenance
sweep (`app/agents_platform/maintenance.py`) runs it. Account erasure deletes a user's rows and the data export includes them.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp_server.audit_models import ID_MAX, McpToolCall

__all__ = [
    "ACTIVITY_LIMIT_DEFAULT",
    "ACTIVITY_LIMIT_MAX",
    "PURGE_BATCH_SIZE",
    "SqlToolCallAuditWriter",
    "ToolCallAuditWriter",
    "ToolCallRecord",
    "ToolErrorCode",
    "ToolOutcome",
    "digest_arguments",
    "list_activity",
    "purge_expired_tool_calls",
]

ACTIVITY_LIMIT_DEFAULT = 50
ACTIVITY_LIMIT_MAX = 200
PURGE_BATCH_SIZE = 500

SessionScope = Callable[[], AbstractAsyncContextManager[AsyncSession]]


class ToolOutcome(StrEnum):
    """How one tool call ended. The audit column, the metric label and the span attribute all use these values."""

    OK = "ok"
    WARNED = "warned"  # proposal created, but the provenance gate warned
    BLOCKED = "blocked"  # the provenance gate refused the proposal (a normal result, not a tool error)
    DENIED = "denied"  # no or wrong credentials: unauthenticated, missing scope, home not available
    RATE_LIMITED = "rate_limited"
    TOOL_ERROR = "tool_error"  # the call was refused for a reason the client can fix (bad argument, unknown tool)
    ERROR = "error"  # unexpected failure inside Volta

    @property
    def is_failure(self) -> bool:
        """True when the client gets an MCP tool error (`isError: true`)."""
        return self in _FAILURE_OUTCOMES


_FAILURE_OUTCOMES = frozenset({ToolOutcome.DENIED, ToolOutcome.RATE_LIMITED, ToolOutcome.TOOL_ERROR, ToolOutcome.ERROR})


class ToolErrorCode(StrEnum):
    """Machine-readable reason of a failed call. Stored as `error_code`; never contains user data."""

    UNAUTHENTICATED = "unauthenticated"
    MISSING_SCOPE = "missing_scope"
    HOME_UNAVAILABLE = "home_unavailable"
    RATE_LIMITED = "rate_limited"
    INVALID_ARGUMENT = "invalid_argument"
    UNKNOWN_TOOL = "unknown_tool"
    INTERNAL = "internal_error"


def _canonical_json(arguments: Mapping[str, object]) -> str:
    return json.dumps(arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def digest_arguments(arguments: Mapping[str, object]) -> str:
    """SHA-256 hex of the arguments' canonical JSON (sorted keys, no whitespace). Stable across key order."""
    return hashlib.sha256(_canonical_json(arguments).encode("utf-8")).hexdigest()


def _clip(value: str | None) -> str | None:
    return None if value is None else value[:ID_MAX]


@dataclass(frozen=True, slots=True)
class ToolCallRecord:
    """One finished tool call, as stored. Build it with `from_call` so the arguments are reduced to keys and a digest."""

    created_at: datetime
    user_id: uuid.UUID
    household_id: str
    client_id: str
    client_name: str | None
    token_id: str
    tool: str
    outcome: ToolOutcome
    error_code: str | None
    duration_ms: int
    arg_keys: tuple[str, ...]
    args_digest: str

    @classmethod
    def from_call(
        cls,
        *,
        created_at: datetime,
        user_id: uuid.UUID,
        household_id: str,
        client_id: str,
        client_name: str | None,
        token_id: str,
        tool: str,
        outcome: ToolOutcome,
        error_code: str | None,
        duration_ms: int,
        arguments: Mapping[str, object],
    ) -> ToolCallRecord:
        return cls(
            created_at=created_at,
            user_id=user_id,
            household_id=household_id,
            client_id=client_id,
            client_name=client_name,
            token_id=token_id,
            tool=tool,
            outcome=outcome,
            error_code=error_code,
            duration_ms=max(0, duration_ms),
            arg_keys=tuple(sorted(arguments)),
            args_digest=digest_arguments(arguments),
        )

    def to_row(self) -> McpToolCall:
        return McpToolCall(
            created_at=self.created_at,
            user_id=self.user_id,
            household_id=_clip(self.household_id),
            client_id=_clip(self.client_id),
            client_name=_clip(self.client_name),
            token_id=_clip(self.token_id),
            tool=_clip(self.tool),
            outcome=self.outcome.value,
            error_code=_clip(self.error_code),
            duration_ms=self.duration_ms,
            arg_keys_json=json.dumps(list(self.arg_keys)),
            args_digest=self.args_digest,
        )


class ToolCallAuditWriter(Protocol):
    """Stores one record. May raise: the caller (`lifecycle.py`) fails open and counts the failure."""

    async def write(self, record: ToolCallRecord) -> None: ...


class SqlToolCallAuditWriter:
    """Writes each record in its own session from `session_scope`, which must commit on a clean exit."""

    def __init__(self, session_scope: SessionScope) -> None:
        self._session_scope = session_scope

    async def write(self, record: ToolCallRecord) -> None:
        async with self._session_scope() as session:
            session.add(record.to_row())
            await session.flush()


# --- reading back -----------------------------------------------------------------------------------------------------


async def list_activity(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    household_id: str | None = None,
    limit: int = ACTIVITY_LIMIT_DEFAULT,
) -> Sequence[McpToolCall]:
    """The user's tool calls, newest first; only one home's when `household_id` is given. Always filtered by `user_id`."""
    stmt = select(McpToolCall).where(McpToolCall.user_id == user_id)
    if household_id is not None:
        stmt = stmt.where(McpToolCall.household_id == household_id)
    stmt = stmt.order_by(McpToolCall.created_at.desc(), McpToolCall.id.desc()).limit(limit)
    return (await session.execute(stmt)).scalars().all()


# --- retention --------------------------------------------------------------------------------------------------------


async def purge_expired_tool_calls(
    session: AsyncSession,
    *,
    retention_days: int,
    now: datetime,
    batch_size: int = PURGE_BATCH_SIZE,
) -> int:
    """Delete rows created before `now - retention_days`, `batch_size` at a time. Returns how many; the caller commits."""
    if retention_days < 1 or batch_size < 1:
        raise ValueError("retention_days and batch_size must be at least 1")
    cutoff = now - timedelta(days=retention_days)
    removed = 0
    while True:
        ids = list(
            (
                await session.execute(
                    select(McpToolCall.id).where(McpToolCall.created_at < cutoff).order_by(McpToolCall.created_at).limit(batch_size)
                )
            ).scalars()
        )
        if not ids:
            return removed
        await session.execute(delete(McpToolCall).where(McpToolCall.id.in_(ids)).execution_options(synchronize_session=False))
        removed += len(ids)
        if len(ids) < batch_size:
            return removed
