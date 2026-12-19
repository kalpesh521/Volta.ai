"""
  POST /integrations/mcp/tokens         mint an MCP access token for one client and one home (201)
  POST /integrations/mcp/tokens/revoke  deny-list one of your own MCP tokens until it expires (204)
  GET  /integrations/mcp/activity       your AI clients' recent tool calls, newest first (audit rows, no arguments)

A signed-in user (normal login JWT) mints a token here and pastes it into an MCP client's config; the client then
calls `settings.MCP_PUBLIC_URL` with it. Token design, threat model and limits: `app/mcp_server/auth.py`.

This router is mounted by the MCP server wiring only when `MCP_ENABLED` is set.

Do not add `from __future__ import annotations` in this file (FastAPI and slowapi resolve annotations at import).
"""
import logging
import time
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.exceptions import ForbiddenError
from app.core.metrics import MCP_LEDGER_ERRORS, MCP_TOKENS
from app.core.rate_limit import limiter
from app.mcp_server.audit import ACTIVITY_LIMIT_DEFAULT, ACTIVITY_LIMIT_MAX, list_activity
from app.mcp_server.auth import (
    InvalidMcpToken,
    McpHomeNotFoundError,
    McpStoreUnavailableError,
    McpTokenNotFoundError,
    McpTokenRequestError,
    decode_mcp_token_allow_expired,
    get_revocation_store,
    mint_token,
    normalize_client_id,
    normalize_scopes,
)
from app.mcp_server.contracts import ALL_SCOPES, SCOPE_ENERGY_READ, SCOPE_KNOWLEDGE_READ, RevocationStore, StoreUnavailableError
from app.models.user import User
from app.modules.energy.schemas import _HOUSEHOLD_ID_PATTERN
from app.modules.onboarding.deps import get_onboarding_repository
from app.modules.onboarding.models import SolarSystem
from app.modules.onboarding.repository import OnboardingRepository

logger = logging.getLogger("volta.mcp")

router = APIRouter(prefix="/integrations/mcp", tags=["mcp"])

# Least privilege: a client gets read access unless the user explicitly asks for `actions:propose`.
DEFAULT_SCOPES: tuple[str, ...] = (SCOPE_ENERGY_READ, SCOPE_KNOWLEDGE_READ)
_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


class MintTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_name: str = Field(min_length=1, max_length=64, description="Name of the MCP client, e.g. claude-desktop")
    household_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=_HOUSEHOLD_ID_PATTERN, description="Omit for the primary home"
    )
    scopes: list[str] | None = Field(default=None, min_length=1, max_length=8)
    ttl_minutes: int | None = Field(default=None, ge=1)

    @field_validator("client_name")
    @classmethod
    def _client_name(cls, value: str) -> str:
        return normalize_client_id(value)

    @field_validator("scopes")
    @classmethod
    def _scopes(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else list(normalize_scopes(value))


class MintTokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    token_id: str
    expires_at: datetime
    scopes: list[str]
    household_id: str
    client_id: str
    mcp_url: str


class ToolCallActivity(BaseModel):
    """One audited tool call. The arguments are never stored, so they are not here either."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    client_id: str
    client_name: str | None
    tool: str
    outcome: str
    error_code: str | None
    duration_ms: int
    household_id: str


class McpConnectionInfo(BaseModel):
    """What an AI app needs to connect: the MCP address, and whether it can sign in with OAuth or needs a token."""

    mcp_url: str
    oauth_enabled: bool
    scopes: list[str]


class RevokeTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=4096)


async def _resolve_home(
    requested: str | None, user: User, repo: OnboardingRepository
) -> SolarSystem:
    """Same rules as `require_my_completed_system`: someone else's or unknown home is 404, incomplete is 403."""
    household_id = (requested or "").strip()
    if household_id:
        system = await repo.get_system_by_household(household_id)
        if system is None or system.user_id != user.id:
            raise McpHomeNotFoundError()
    else:
        system = await repo.get_primary_system(user.id)
        if system is None:
            raise ForbiddenError("Complete onboarding before connecting an AI client.")
    if not system.is_complete:
        raise ForbiddenError("Complete onboarding before connecting an AI client.")
    return system


@router.post(
    "/tokens",
    response_model=MintTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue an MCP access token for one client and one home",
)
@limiter.limit(settings.RATE_LIMIT_MCP_TOKENS)
async def issue_token(
    request: Request,
    response: Response,
    payload: MintTokenRequest,
    current_user: User = Depends(get_current_user),
    repo: OnboardingRepository = Depends(get_onboarding_repository),
) -> MintTokenResponse:
    system = await _resolve_home(payload.household_id, current_user, repo)
    try:
        minted = mint_token(
            user_id=current_user.id,
            household_id=system.household_id,
            client_id=payload.client_name,
            scopes=payload.scopes or DEFAULT_SCOPES,
            ttl_minutes=payload.ttl_minutes or settings.MCP_TOKEN_TTL_MINUTES,
        )
    except ValueError as exc:
        raise McpTokenRequestError(str(exc)) from exc

    MCP_TOKENS.labels(event="issued").inc()
    logger.info(
        "mcp token issued user=%s jti=%s client=%r scopes=%s",
        current_user.id, minted.token_id, minted.client_id, ",".join(minted.scopes),
    )
    response.headers.update(_NO_STORE)
    return MintTokenResponse(
        access_token=minted.token,
        token_id=minted.token_id,
        expires_at=minted.expires_at,
        scopes=list(minted.scopes),
        household_id=minted.household_id,
        client_id=minted.client_id,
        mcp_url=settings.MCP_PUBLIC_URL,
    )


@router.post(
    "/tokens/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Revoke one of your MCP access tokens",
)
@limiter.limit(settings.RATE_LIMIT_MCP_TOKENS)
async def revoke_token(
    request: Request,
    payload: RevokeTokenRequest,
    current_user: User = Depends(get_current_user),
    revocations: RevocationStore = Depends(get_revocation_store),
) -> Response:
    try:
        claims = decode_mcp_token_allow_expired(payload.token)
    except InvalidMcpToken as exc:
        raise McpTokenNotFoundError() from exc
    if uuid.UUID(claims["sub"]) != current_user.id:
        raise McpTokenNotFoundError()

    # The verifier accepts a token up to the decode leeway after `exp`, so deny it that long too.
    deny_until = float(claims["exp"]) + settings.JWT_LEEWAY_SECONDS
    if deny_until <= time.time():
        return Response(status_code=status.HTTP_204_NO_CONTENT)  # already unusable: nothing to store
    try:
        await revocations.revoke(claims["jti"], expires_at=deny_until)
    except StoreUnavailableError as exc:
        MCP_LEDGER_ERRORS.labels(operation="revocation").inc()
        logger.error("mcp token revoke failed: store unavailable user=%s jti=%s", current_user.id, claims["jti"])
        raise McpStoreUnavailableError() from exc

    MCP_TOKENS.labels(event="revoked").inc()
    logger.info("mcp token revoked user=%s jti=%s", current_user.id, claims["jti"])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/activity",
    response_model=list[ToolCallActivity],
    summary="Your AI clients' recent MCP tool calls, newest first",
)
async def list_tool_activity(
    limit: int = Query(default=ACTIVITY_LIMIT_DEFAULT, ge=1, le=ACTIVITY_LIMIT_MAX),
    household_id: str | None = Query(default=None, min_length=1, max_length=64, pattern=_HOUSEHOLD_ID_PATTERN),
    current_user: User = Depends(get_current_user),
    repo: OnboardingRepository = Depends(get_onboarding_repository),
    db: AsyncSession = Depends(get_db),
) -> list[ToolCallActivity]:
    """All of the caller's homes, or one of them. Another user's or an unknown home is 404, like the token endpoints."""
    if household_id is not None:
        system = await repo.get_system_by_household(household_id)
        if system is None or system.user_id != current_user.id:
            raise McpHomeNotFoundError()
    rows = await list_activity(db, user_id=current_user.id, household_id=household_id, limit=limit)
    return [ToolCallActivity.model_validate(row) for row in rows]


@router.get(
    "/info",
    response_model=McpConnectionInfo,
    summary="The MCP address and sign-in method, for the app's connection instructions",
)
async def connection_info(_current_user: User = Depends(get_current_user)) -> McpConnectionInfo:
    """
    The browser reaches the API through a relative proxy, so it cannot know the public MCP address itself. Login is
    required only to keep the deployment's address out of anonymous reach; nothing here is per-user.
    """
    return McpConnectionInfo(
        mcp_url=settings.MCP_PUBLIC_URL,
        oauth_enabled=settings.MCP_OAUTH_ENABLED,
        scopes=sorted(ALL_SCOPES),
    )
