"""`mcp_tool_calls`: one row per MCP tool call (who, which tool, with what outcome, how long). Written by `audit.py`.

Arguments are never stored: only their sorted key names and a SHA-256 digest of their canonical JSON. A search query or a
device request can be private, and the request text of a proposal is already kept, under access control, by the action
audit (`action_proposals` / `action_audit_events`).
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import GUID

ID_MAX = 64  # client id, client name, tool name, error code, household id and token id columns


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class McpToolCall(Base):
    __tablename__ = "mcp_tool_calls"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_utcnow, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    household_id: Mapped[str] = mapped_column(String(ID_MAX), nullable=False)
    client_id: Mapped[str] = mapped_column(String(ID_MAX), nullable=False)
    client_name: Mapped[str | None] = mapped_column(String(ID_MAX), nullable=True)
    token_id: Mapped[str] = mapped_column(String(ID_MAX), nullable=False)  # the token's jti, never the token
    tool: Mapped[str] = mapped_column(String(ID_MAX), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)  # audit.ToolOutcome
    error_code: Mapped[str | None] = mapped_column(String(ID_MAX), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    arg_keys_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    args_digest: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256 hex of the canonical JSON arguments



# Activity lists (newest first, per user or per home) and the retention sweep (by age).
Index("ix_mcp_tool_calls_user_created", McpToolCall.user_id, McpToolCall.created_at.desc())
Index("ix_mcp_tool_calls_household_created", McpToolCall.household_id, McpToolCall.created_at.desc())
Index("ix_mcp_tool_calls_created_at", McpToolCall.created_at)
