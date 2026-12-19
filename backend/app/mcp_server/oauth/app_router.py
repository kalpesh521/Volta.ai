"""
The Volta app's side of "Sign in to Volta" (normal login required):

  GET    /integrations/mcp/oauth/requests/{request_id}          what an AI app asks for, and the user's homes
  POST   /integrations/mcp/oauth/requests/{request_id}/approve  approve for one home and chosen scopes -> {redirect_to}
  POST   /integrations/mcp/oauth/requests/{request_id}/deny     deny -> {redirect_to}
  GET    /integrations/mcp/connections                          the user's connected AI apps, across homes
  DELETE /integrations/mcp/connections/{grant_id}               disconnect: refresh and live access tokens stop now

Mounted with the OAuth server (`mount.py`) only when MCP_ENABLED and MCP_OAUTH_ENABLED. Behaviour: `consent.py`.

Do not add `from __future__ import annotations` in this file (FastAPI and slowapi resolve annotations at import).
"""
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime

from fastapi import APIRouter, Depends, Path, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import limiter
from app.mcp_server.auth import display_client_name, get_revocation_store
from app.mcp_server.contracts import RevocationStore
from app.mcp_server.oauth.config import OAuthConfig
from app.mcp_server.oauth.consent import ConnectionView, ConsentService, ConsentView, home_label
from app.mcp_server.oauth.deps import get_oauth_clock, get_oauth_config, get_oauth_state_store
from app.mcp_server.oauth.grants import utc_from_epoch
from app.mcp_server.oauth.models import McpOAuthClient
from app.mcp_server.oauth.redirects import redirect_display_host
from app.mcp_server.oauth.repository import as_utc
from app.mcp_server.oauth.scopes import SCOPE_CATALOGUE
from app.mcp_server.oauth.state import OAuthStateStore
from app.models.user import User
from app.modules.energy.schemas import _HOUSEHOLD_ID_PATTERN
from app.modules.onboarding.models import SolarSystem

router = APIRouter(prefix="/integrations/mcp", tags=["mcp"])

UNNAMED_CLIENT = "Unnamed app"
_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
_REQUEST_ID = Path(max_length=64)


# --- schemas ------------------------------------------------------------------------------------------------------------


class ConsentClientOut(BaseModel):
    client_id: str
    client_name: str
    client_uri: str | None
    redirect_host: str
    verified: bool = False  # names and URIs are self-declared at registration; Volta has not verified them


class ConsentScopeOut(BaseModel):
    scope: str
    label: str
    description: str
    default_selected: bool
    sensitive: bool


class ConsentHomeOut(BaseModel):
    household_id: str
    label: str
    system_type: str
    location: str | None
    is_primary: bool


class ConsentRequestOut(BaseModel):
    request_id: str
    client: ConsentClientOut
    requested_scopes: list[str]
    scopes: list[ConsentScopeOut]
    homes: list[ConsentHomeOut]
    expires_at: datetime


class ApproveConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(min_length=1, max_length=64, pattern=_HOUSEHOLD_ID_PATTERN)
    scopes: list[str] = Field(min_length=1, max_length=len(SCOPE_CATALOGUE))


class RedirectOut(BaseModel):
    redirect_to: str


class ConnectionOut(BaseModel):
    grant_id: str
    client_id: str
    client_name: str
    household_id: str
    home_label: str | None
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None


# --- mapping ------------------------------------------------------------------------------------------------------------


def _client_name(client: McpOAuthClient) -> str:
    return display_client_name(client.client_name) or UNNAMED_CLIENT


def _home_out(system: SolarSystem) -> ConsentHomeOut:
    return ConsentHomeOut(
        household_id=system.household_id,
        label=home_label(system),
        system_type=system.system_type,
        location=system.location,
        is_primary=system.is_primary,
    )


def _consent_out(view: ConsentView) -> ConsentRequestOut:
    request, client = view.request, view.client
    return ConsentRequestOut(
        request_id=request.request_id,
        client=ConsentClientOut(
            client_id=client.client_id,
            client_name=_client_name(client),
            client_uri=client.client_uri,
            redirect_host=redirect_display_host(request.redirect_uri),
        ),
        requested_scopes=list(request.scopes),
        scopes=[ConsentScopeOut(**asdict(SCOPE_CATALOGUE[scope])) for scope in request.scopes],
        homes=[_home_out(system) for system in view.homes],
        expires_at=utc_from_epoch(request.expires_at),
    )


def _connection_out(view: ConnectionView) -> ConnectionOut:
    grant = view.grant
    return ConnectionOut(
        grant_id=grant.id.hex,
        client_id=grant.client_id,
        client_name=_client_name(view.client),
        household_id=grant.household_id,
        home_label=home_label(view.home) if view.home is not None else None,
        scopes=grant.scope_list,
        created_at=as_utc(grant.created_at),
        last_used_at=as_utc(grant.last_used_at),
        expires_at=view.expires_at,
    )


# --- dependencies -------------------------------------------------------------------------------------------------------


def get_consent_service(
    db: AsyncSession = Depends(get_db),
    state: OAuthStateStore = Depends(get_oauth_state_store),
    revocations: RevocationStore = Depends(get_revocation_store),
    config: OAuthConfig = Depends(get_oauth_config),
    clock: Callable[[], float] = Depends(get_oauth_clock),
) -> ConsentService:
    return ConsentService(db, state=state, revocations=revocations, config=config, clock=clock)


# --- routes -------------------------------------------------------------------------------------------------------------


@router.get(
    "/oauth/requests/{request_id}",
    response_model=ConsentRequestOut,
    summary="Read a pending 'Sign in to Volta' request from an AI app",
)
async def read_consent_request(
    response: Response,
    request_id: str = _REQUEST_ID,
    current_user: User = Depends(get_current_user),
    service: ConsentService = Depends(get_consent_service),
) -> ConsentRequestOut:
    response.headers.update(_NO_STORE)
    return _consent_out(await service.view(request_id, current_user))


@router.post(
    "/oauth/requests/{request_id}/approve",
    response_model=RedirectOut,
    summary="Approve an AI app for one home and the chosen permissions",
)
@limiter.limit(settings.RATE_LIMIT_MCP_OAUTH)
async def approve_consent_request(
    request: Request,
    response: Response,
    payload: ApproveConsentIn,
    request_id: str = _REQUEST_ID,
    current_user: User = Depends(get_current_user),
    service: ConsentService = Depends(get_consent_service),
) -> RedirectOut:
    redirect_to = await service.approve(
        request_id, current_user, household_id=payload.household_id, scopes=payload.scopes
    )
    response.headers.update(_NO_STORE)
    return RedirectOut(redirect_to=redirect_to)


@router.post(
    "/oauth/requests/{request_id}/deny",
    response_model=RedirectOut,
    summary="Deny an AI app's sign-in request",
)
@limiter.limit(settings.RATE_LIMIT_MCP_OAUTH)
async def deny_consent_request(
    request: Request,
    response: Response,
    request_id: str = _REQUEST_ID,
    current_user: User = Depends(get_current_user),
    service: ConsentService = Depends(get_consent_service),
) -> RedirectOut:
    redirect_to = await service.deny(request_id, current_user)
    response.headers.update(_NO_STORE)
    return RedirectOut(redirect_to=redirect_to)


@router.get(
    "/connections",
    response_model=list[ConnectionOut],
    summary="AI apps connected to your homes",
)
async def list_connections(
    current_user: User = Depends(get_current_user),
    service: ConsentService = Depends(get_consent_service),
) -> list[ConnectionOut]:
    return [_connection_out(view) for view in await service.connections(current_user)]


@router.delete(
    "/connections/{grant_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Disconnect an AI app: its tokens stop working immediately",
)
@limiter.limit(settings.RATE_LIMIT_MCP_OAUTH)
async def delete_connection(
    request: Request,
    grant_id: str = Path(max_length=64),
    current_user: User = Depends(get_current_user),
    service: ConsentService = Depends(get_consent_service),
) -> Response:
    await service.disconnect(current_user, grant_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
