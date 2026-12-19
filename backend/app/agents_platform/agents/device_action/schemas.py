"""HTTP contract for propose → confirm. Nothing is applied inside this response."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ActionStatus = Literal["rejected", "awaiting_confirmation", "expired", "cancelled", "queued", "applied", "failed"]
OriginKind = Literal["app", "mcp"]


class ProposeActionRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class ConfirmActionRequest(BaseModel):
    confirmed: bool


class AuditEventOut(BaseModel):
    event: str
    command_id: str | None = None
    created_at: datetime


class ActionSourceOut(BaseModel):
    """One source the provenance gate saw before the proposal (the shape of `mcp_server.contracts.Source.public()`)."""

    kind: str
    ref: str
    title: str = ""
    page: int | None = None
    trust: Literal["trusted", "untrusted"]


class ActionProvenanceOut(BaseModel):
    """
    What the MCP provenance gate decided for a proposal made by an MCP client.

    Only "allow" and "warn" can appear: a "block" verdict never creates a proposal, it only writes an audit row.
    """

    verdict: Literal["allow", "warn"]
    reasons: list[str] = Field(default_factory=list)
    sources: list[ActionSourceOut] = Field(default_factory=list)


class ActionOrigin(BaseModel):
    """
    Where a proposal came from, stored with it so the app can say who asked ("requested by claude-desktop via MCP").

    `kind="app"` is the Volta app itself (Suryaa chat, the REST propose endpoint) and carries nothing else. `kind="mcp"`
    must name the client (the MCP token's `client_id`) and may carry the gate's provenance.
    """

    model_config = ConfigDict(frozen=True)

    kind: OriginKind = "app"
    client: str | None = Field(default=None, min_length=1, max_length=64)
    provenance: ActionProvenanceOut | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "ActionOrigin":
        if self.kind == "mcp" and not self.client:
            raise ValueError("an MCP origin must name its client")
        if self.kind == "app" and (self.client is not None or self.provenance is not None):
            raise ValueError("an app origin carries no client or provenance")
        return self


class ActionResponse(BaseModel):
    proposal_id: str
    status: ActionStatus
    device: str | None = None
    command: str | None = None
    duration_minutes: int | None = None
    level_percent: float | None = None  # the requested level, only for the `set_level` command
    reasons: list[str] = Field(default_factory=list)
    checks: dict[str, str] = Field(default_factory=dict)
    message: str
    command_id: str | None = None
    expires_at: datetime | None = None
    audit: list[AuditEventOut] = Field(default_factory=list)
    origin: OriginKind = "app"
    origin_client: str | None = None  # the MCP client name; None for "app"
    request_text: str | None = None  # the request as the user (or the client) wrote it
    provenance: ActionProvenanceOut | None = None  # MCP proposals only
    created_at: datetime | None = None
