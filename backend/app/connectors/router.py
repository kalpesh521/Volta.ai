"""
Inverter connection API (prefix /energy).

  GET    /energy/connectors/providers            catalogue (auth)
  GET    /energy/me/connection                   where this home's data comes from   (?household_id= optional)
  POST   /energy/me/connection/test              one live fetch, nothing saved        (rate-limited)
  PUT    /energy/me/connection                   test, then save (encrypted)          (rate-limited)
  DELETE /energy/me/connection                   back to the simulator (204)
  POST   /energy/connectors/webhook/{token}      push readings (no JWT; token by hash; rate-limited)

Credentials are write-only: no response ever contains them. Validation failures are HTTP 400 (app-wide convention).

Do not add `from __future__ import annotations` here: slowapi wraps the limited endpoints and cannot resolve postponed
annotations.
"""
import json
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.adapters import PROVIDERS, get_adapter
from app.connectors.publisher import TelemetryPublisher, default_publisher
from app.connectors.service import AdapterFactory, ConnectorNotFound, ConnectorService, connection_out
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.exceptions import AppError
from app.core.rate_limit import limiter
from app.models.user import User
from app.modules.energy.access import require_my_completed_system
from app.modules.onboarding.models import SolarSystem

router = APIRouter(prefix="/energy", tags=["energy-connectors"])

RATE_LIMIT_CONNECTION_TEST = "10/minute"
MAX_WEBHOOK_BODY_BYTES = 256 * 1024

_publisher: TelemetryPublisher | None = None


def get_connector_adapters() -> AdapterFactory:
    return get_adapter


def get_telemetry_publisher() -> TelemetryPublisher:
    global _publisher
    if _publisher is None:
        _publisher = default_publisher()
    return _publisher


class ConnectionBody(BaseModel):
    provider: str = Field(min_length=1, max_length=20)
    credentials: dict[str, Any] = Field(default_factory=dict)

    @field_validator("credentials")
    @classmethod
    def _small(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(value) > 10:
            raise ValueError("too many credential fields")
        return value


def _service(db: AsyncSession, adapters: AdapterFactory, publisher: TelemetryPublisher | None = None) -> ConnectorService:
    return ConnectorService(db, adapters=adapters, publisher=publisher)


@router.get("/connectors/providers", summary="Inverter brands Volta can read, and what each needs")
async def list_providers(_: User = Depends(get_current_user)) -> dict:
    return {"providers": [info.as_dict() for info in PROVIDERS]}


@router.get("/me/connection", summary="Where this home's live data comes from")
async def get_connection(
    system: SolarSystem = Depends(require_my_completed_system),
    db: AsyncSession = Depends(get_db),
    adapters: AdapterFactory = Depends(get_connector_adapters),
) -> dict:
    return connection_out(await _service(db, adapters).get_row(system.household_id))


@router.post("/me/connection/test", summary="Try the credentials once; nothing is saved")
@limiter.limit(RATE_LIMIT_CONNECTION_TEST)
async def test_connection(
    request: Request,
    body: ConnectionBody,
    system: SolarSystem = Depends(require_my_completed_system),
    db: AsyncSession = Depends(get_db),
    adapters: AdapterFactory = Depends(get_connector_adapters),
) -> dict:
    return await _service(db, adapters).test(system, body.provider, body.credentials)


@router.put("/me/connection", summary="Test, then save the connection (credentials encrypted)")
@limiter.limit(RATE_LIMIT_CONNECTION_TEST)
async def put_connection(
    request: Request,
    body: ConnectionBody,
    system: SolarSystem = Depends(require_my_completed_system),
    db: AsyncSession = Depends(get_db),
    adapters: AdapterFactory = Depends(get_connector_adapters),
) -> dict:
    return await _service(db, adapters).save(
        system, body.provider, body.credentials, base_url=str(request.base_url)
    )


@router.delete("/me/connection", status_code=status.HTTP_204_NO_CONTENT, summary="Disconnect; the home goes back to demo data")
async def delete_connection(
    system: SolarSystem = Depends(require_my_completed_system),
    db: AsyncSession = Depends(get_db),
    adapters: AdapterFactory = Depends(get_connector_adapters),
) -> Response:
    await _service(db, adapters).remove(system)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/connectors/webhook/{token}",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Push readings for a webhook-connected home (the token is the credential)",
)
@limiter.limit(settings.RATE_LIMIT_INGEST)
async def webhook_push(
    request: Request,
    token: str,
    db: AsyncSession = Depends(get_db),
    adapters: AdapterFactory = Depends(get_connector_adapters),
    publisher: TelemetryPublisher = Depends(get_telemetry_publisher),
) -> dict:
    if not settings.CONNECTORS_ENABLED or not (20 <= len(token) <= 128):
        raise ConnectorNotFound("Unknown webhook")
    raw = await request.body()
    if len(raw) > MAX_WEBHOOK_BODY_BYTES:
        raise AppError("Request body too large", code="validation_error")
    try:
        body = json.loads(raw or b"null")
    except (ValueError, UnicodeDecodeError):
        raise AppError("Body must be JSON", code="validation_error") from None
    return await _service(db, adapters, publisher).accept_webhook(token, body)
