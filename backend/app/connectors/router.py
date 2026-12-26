"""
Inverter connection API (prefix /energy).

  GET    /energy/connectors/providers            catalogue (auth)
  GET    /energy/me/connection                   where this home's data comes from   (?household_id= optional)
  POST   /energy/me/connection/test              one live fetch, nothing saved        (rate-limited)
  PUT    /energy/me/connection                   test, then save (encrypted)          (rate-limited)
  DELETE /energy/me/connection                   back to the simulator (204)
  POST   /energy/connectors/webhook/{token}      push readings (no JWT; token by hash; rate-limited per IP and per token)

Credentials are write-only: no response ever contains them. Validation failures are HTTP 400 (app-wide convention).

Do not add `from __future__ import annotations` here: slowapi wraps the limited endpoints and cannot resolve postponed
annotations.
"""
import hashlib
import json
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.adapters import PROVIDERS, get_adapter
from app.connectors.publisher import TelemetryPublisher, default_publisher
from app.connectors.service import (
    AdapterFactory,
    ConnectorNotFound,
    ConnectorService,
    ConnectorUnavailable,
    TimezoneResolver,
    connection_out,
    default_timezone_resolver,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.exceptions import AppError
from app.core.metrics import CONNECTOR_WEBHOOK_REQUESTS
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


def get_timezone_resolver() -> TimezoneResolver:
    return default_timezone_resolver


def webhook_token_key(request: Request) -> str:
    """Rate-limit key for one webhook URL: a short hash of the token, so the raw token never reaches the limiter's
    storage. Pushes from one IP for several homes each get their own bucket; a leaked URL hammered from many IPs is
    still capped."""
    token = str(request.path_params.get("token", ""))
    return "webhook:" + hashlib.sha256(token.encode()).hexdigest()[:16]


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


def _service(
    db: AsyncSession,
    adapters: AdapterFactory,
    publisher: TelemetryPublisher | None = None,
    timezones: TimezoneResolver | None = None,
) -> ConnectorService:
    return ConnectorService(db, adapters=adapters, publisher=publisher, timezones=timezones)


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
    timezones: TimezoneResolver = Depends(get_timezone_resolver),
) -> dict:
    # The device posts straight to the API, so the address must be the API's public one. The request's own base URL
    # is wrong behind any proxy (through the web app's /api proxy it came out as the web app's host without /api).
    return await _service(db, adapters, timezones=timezones).save(
        system, body.provider, body.credentials, base_url=settings.API_PUBLIC_URL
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
@limiter.limit(settings.CONNECTOR_WEBHOOK_RATE_LIMIT, key_func=webhook_token_key)
async def webhook_push(
    request: Request,
    token: str,
    db: AsyncSession = Depends(get_db),
    adapters: AdapterFactory = Depends(get_connector_adapters),
    publisher: TelemetryPublisher = Depends(get_telemetry_publisher),
) -> dict:
    outcome = "error"
    try:
        if not settings.CONNECTORS_ENABLED or not (20 <= len(token) <= 128):
            raise ConnectorNotFound("Unknown webhook")
        raw = await request.body()
        if len(raw) > MAX_WEBHOOK_BODY_BYTES:
            outcome = "too_large"
            raise AppError("Request body too large", code="validation_error")
        try:
            body = json.loads(raw or b"null")
        except (ValueError, UnicodeDecodeError):
            raise AppError("Body must be JSON", code="validation_error") from None
        result = await _service(db, adapters, publisher).accept_webhook(token, body)
        outcome = "accepted"
        return result
    except ConnectorNotFound:
        outcome = "unknown_token"
        raise
    except ConnectorUnavailable:
        outcome = "unavailable"
        raise
    except AppError:
        if outcome != "too_large":
            outcome = "invalid_body"
        raise
    finally:
        CONNECTOR_WEBHOOK_REQUESTS.labels(outcome=outcome).inc()
