"""
Connection management (test, save, remove), the webhook intake, and the helpers the worker shares.

One connection per home. Saving runs one live fetch first and stores nothing unless it works. Credentials are sealed
with `secrets.encrypt_credentials` and never leave this module in any response or log line.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets as token_secrets
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.connectors.adapters import get_adapter, provider_info
from app.connectors.adapters.webhook import WebhookParseError, parse_readings
from app.connectors.contracts import AdapterError, Capabilities, HomeFacts, InverterAdapter, PartialReading
from app.connectors.models import (
    LIVE_STATUSES,
    STATUS_ACTIVE,
    HomeDataConnection,
)
from app.connectors.normalizer import CounterState, NormalizeOutcome, normalize
from app.connectors.publisher import TelemetryPublisher
from app.connectors.secrets import encrypt_credentials
from app.connectors.timezones import resolve_timezone, valid_timezone, zone_or_default
from app.core.config import settings
from app.core.exceptions import AppError
from app.core.metrics import CONNECTOR_READINGS_PUBLISHED, CONNECTOR_SAMPLES_SKIPPED
from app.modules.energy.profile import battery_usable_kwh
from app.modules.energy.schemas import TelemetryRecord
from app.modules.onboarding.enums import SystemType
from app.modules.onboarding.models import SolarSystem

logger = logging.getLogger("volta.connectors")

DEFAULT_TIMEZONE = "Asia/Kolkata"  # the code default of CONNECTOR_DEFAULT_TIMEZONE
DEMO_LABEL = "Demo data"
WEBHOOK_PATH = "/energy/connectors/webhook/"
_MAX_CREDENTIAL_CHARS = 256
_SAMPLE_FIELDS = (
    "solar_power_kw", "home_load_power_kw", "grid_import_power_kw", "grid_export_power_kw", "battery_soc_percent",
)

AdapterFactory = Callable[[str], InverterAdapter]
# Place name (onboarding `location`) -> IANA zone, or None when it cannot be told.
TimezoneResolver = Callable[[str | None], Awaitable[str | None]]

_SKIP_REASONS = frozenset({"stale_or_duplicate", "insufficient_fields", "invalid_record"})


class ConnectionTestFailed(AppError):
    code = "connection_test_failed"


class ConnectorNotFound(AppError):
    status_code = 404
    code = "not_found"


class ConnectorUnavailable(AppError):
    status_code = 503
    code = "connector_unavailable"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def short_error(message: str) -> str:
    return message.strip().replace("\n", " ")[:200]


async def default_timezone_resolver(location: str | None) -> str | None:
    """Open-Meteo geocoding with the configured URL and timeout; None on any failure."""
    return await resolve_timezone(
        location, base_url=settings.CONNECTOR_GEOCODING_URL, timeout_s=settings.CONNECTOR_GEOCODING_TIMEOUT_SECONDS
    )


def skip_reason_label(reason: str) -> str:
    """A bounded metric label for a normalizer skip reason: its prefix (`insufficient_fields:solar` -> `insufficient_fields`)."""
    prefix = (reason or "").split(":", 1)[0]
    return prefix if prefix in _SKIP_REASONS else "other"


def count_skipped(provider: str, reason: str) -> None:
    CONNECTOR_SAMPLES_SKIPPED.labels(provider=provider, reason=skip_reason_label(reason)).inc()


def count_published(provider: str, count: int) -> None:
    if count:
        CONNECTOR_READINGS_PUBLISHED.labels(provider=provider).inc(count)


def home_facts(system: SolarSystem, provider: str, timezone: str | None = None) -> HomeFacts:
    """
    What the normalizer needs from onboarding. `timezone` is the zone stored on the connection (looked up from the
    onboarding location when it was saved); missing or unknown: `CONNECTOR_DEFAULT_TIMEZONE`.
    """
    battery = system.battery_config
    has_battery = system.system_type != SystemType.ON_GRID.value and battery is not None
    usable = None
    if has_battery and battery is not None:
        usable = battery_usable_kwh(float(battery.battery_capacity_kwh), getattr(battery, "usable_capacity_kwh", None))
    return HomeFacts(
        household_id=system.household_id,
        provider=provider,
        timezone=zone_or_default(timezone, settings.CONNECTOR_DEFAULT_TIMEZONE),
        has_battery=has_battery,
        battery_usable_kwh=usable,
    )


def normalize_checked(reading: PartialReading, facts: HomeFacts, state: CounterState) -> NormalizeOutcome:
    """`normalize`, plus the ingest worker's schema check, so a record the worker would dead-letter is skipped here."""
    outcome = normalize(reading, facts, state)
    if outcome.payload is None:
        return outcome
    try:
        TelemetryRecord.model_validate(outcome.payload)
    except ValidationError:
        return NormalizeOutcome(None, "invalid_record", state, outcome.field_quality)
    return outcome


def load_state(row: HomeDataConnection) -> CounterState:
    try:
        return CounterState.model_validate(row.counter_state or {})
    except ValidationError:
        return CounterState()


def connection_out(row: HomeDataConnection | None) -> dict[str, Any]:
    """The GET shape. Never includes credentials or the webhook token."""
    if row is None:
        return {
            "provider": "simulator", "status": "not_connected", "capabilities": None, "last_success_at": None,
            "last_error": None, "poll_interval_s": None, "label": DEMO_LABEL,
        }
    info = provider_info(row.provider)
    return {
        "provider": row.provider,
        "status": row.status,
        "capabilities": Capabilities.model_validate(row.capabilities).model_dump() if row.capabilities else None,
        "last_success_at": row.last_success_at.isoformat() if row.last_success_at else None,
        "last_error": row.last_error,
        "poll_interval_s": row.poll_interval_s,
        "label": info.label if info else row.provider,
    }


async def households_with_live_connection(db: AsyncSession) -> set[str]:
    """
    Homes a real connection owns, in any status: the simulator must not generate ticks for them.

    An `auth_failed` or `paused` connection still owns the home: filling the gap with simulated ticks would mix demo
    numbers into the customer's real history and bills. The home returns to demo data only when the user disconnects.
    """
    rows = await db.execute(
        select(HomeDataConnection.household_id).where(HomeDataConnection.provider != "simulator")
    )
    return set(rows.scalars().all())


def _clean_credentials(provider: str, credentials: dict[str, Any]) -> dict[str, str]:
    info = provider_info(provider)
    assert info is not None
    out: dict[str, str] = {}
    for spec in info.fields:
        value = credentials.get(spec.name)
        if value is None:
            continue
        text = str(value).strip()
        if len(text) > _MAX_CREDENTIAL_CHARS:
            raise ConnectionTestFailed(f"{spec.label} is too long")
        out[spec.name] = text
    return out


class ConnectorService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        adapters: AdapterFactory = get_adapter,
        publisher: TelemetryPublisher | None = None,
        timezones: TimezoneResolver | None = None,
    ) -> None:
        self.db = db
        self.adapters = adapters
        self.publisher = publisher
        self.timezones = timezones or default_timezone_resolver

    async def _home_timezone(self, system: SolarSystem) -> str | None:
        """The home's zone from its onboarding location, or None. Never raises: a save must not fail on it."""
        try:
            return valid_timezone(await self.timezones(getattr(system, "location", None)))
        except Exception:  # noqa: BLE001 - an injected resolver's surprise must not fail the save either
            logger.warning("timezone lookup raised household=%s; using the default zone", system.household_id)
            return None

    async def get_row(self, household_id: str) -> HomeDataConnection | None:
        return (
            await self.db.execute(select(HomeDataConnection).where(HomeDataConnection.household_id == household_id))
        ).scalar_one_or_none()

    def _require_available(self, provider: str):
        info = provider_info(provider)
        if info is None or not info.available:
            raise ConnectionTestFailed(
                info.note if info and info.note else f"Provider '{provider[:20]}' is not supported",
                code="provider_unavailable",
            )
        return info

    async def test(self, system: SolarSystem, provider: str, credentials: dict[str, Any]) -> dict[str, Any]:
        """One live fetch. Nothing is saved. Errors come back in the body (`ok: false`), not as HTTP errors."""
        info = self._require_available(provider)
        clean = _clean_credentials(provider, credentials)
        if not info.supports_polling:
            return {"ok": True, "capabilities": None, "sample": None, "error": None}
        missing = [spec.label for spec in info.fields if spec.required and not clean.get(spec.name)]
        if missing:
            return {"ok": False, "capabilities": None, "sample": None, "error": f"Missing: {', '.join(missing)}"}
        try:
            readings = await self.adapters(provider).fetch_latest(clean)
        except AdapterError as exc:
            return {"ok": False, "capabilities": None, "sample": None, "error": short_error(str(exc))}
        except Exception:  # noqa: BLE001 - a vendor quirk must not become a 500 or leak a traceback
            logger.exception("connector test failed unexpectedly provider=%s", provider)
            return {"ok": False, "capabilities": None, "sample": None, "error": "Unexpected error talking to the inverter"}
        if not readings:
            return {"ok": False, "capabilities": None, "sample": None, "error": "The inverter returned no reading"}
        reading = readings[-1]
        capabilities = Capabilities.from_reading(reading).model_dump()
        outcome = normalize_checked(reading, home_facts(system, provider), CounterState())
        if outcome.payload is None:
            return {
                "ok": False, "capabilities": capabilities, "sample": None,
                "error": f"Connected, but the inverter does not report enough to build a reading ({outcome.reason})",
            }
        sample = {name: outcome.payload.get(name) for name in _SAMPLE_FIELDS}
        if not home_facts(system, provider).has_battery:
            sample["battery_soc_percent"] = None
        return {"ok": True, "capabilities": capabilities, "sample": sample, "error": None}

    async def save(self, system: SolarSystem, provider: str, credentials: dict[str, Any], *, base_url: str) -> dict[str, Any]:
        info = self._require_available(provider)
        result = await self.test(system, provider, credentials)
        if not result["ok"]:
            raise ConnectionTestFailed(f"Could not connect: {result['error']}")
        zone = await self._home_timezone(system)
        row = await self.get_row(system.household_id)
        if row is None:
            row = HomeDataConnection(household_id=system.household_id, provider=provider)
            self.db.add(row)
        now = utcnow()
        row.provider = provider
        row.status = STATUS_ACTIVE
        row.capabilities = result["capabilities"]
        row.counter_state = None  # a new source: counters from the old one mean nothing
        row.last_error = None
        row.consecutive_failures = 0
        row.last_success_at = None
        row.last_attempt_at = None
        row.timezone = zone
        out_extra: dict[str, Any] = {}
        if info.supports_polling:
            row.encrypted_credentials = encrypt_credentials(
                _clean_credentials(provider, credentials), household_id=system.household_id
            )
            row.webhook_token_hash = None
            row.poll_interval_s = info.min_poll_interval_s
            row.next_attempt_at = now  # the worker picks it up on its next tick
        else:
            token = token_secrets.token_urlsafe(32)
            row.encrypted_credentials = None
            row.webhook_token_hash = token_digest(token)
            row.poll_interval_s = None
            row.next_attempt_at = None
            out_extra["webhook_url"] = base_url.rstrip("/") + WEBHOOK_PATH + token
        await self.db.flush()
        logger.info(
            "connection saved household=%s provider=%s timezone=%s", system.household_id, provider, zone or "default"
        )
        return {**connection_out(row), **out_extra}

    async def remove(self, system: SolarSystem) -> None:
        await self.db.execute(delete(HomeDataConnection).where(HomeDataConnection.household_id == system.household_id))
        await self.db.flush()
        logger.info("connection removed household=%s; back to the simulator", system.household_id)

    async def accept_webhook(self, token: str, body: Any) -> dict[str, Any]:
        digest = token_digest(token)
        row = (
            await self.db.execute(
                select(HomeDataConnection)
                .where(HomeDataConnection.webhook_token_hash == digest, HomeDataConnection.provider == "webhook")
                .with_for_update()
            )
        ).scalar_one_or_none()
        if row is None or not hmac.compare_digest(row.webhook_token_hash or "", digest) or row.status not in LIVE_STATUSES:
            raise ConnectorNotFound("Unknown webhook")
        try:
            readings = parse_readings(body)
        except WebhookParseError as exc:
            raise AppError(str(exc), code="validation_error") from None
        system = (
            await self.db.execute(
                select(SolarSystem)
                .where(SolarSystem.household_id == row.household_id)
                .options(selectinload(SolarSystem.battery_config))
            )
        ).scalar_one_or_none()
        if system is None:
            raise ConnectorNotFound("Unknown webhook")
        facts = home_facts(system, "webhook", row.timezone)
        state = load_state(row)
        payloads: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for index, reading in enumerate(readings):
            outcome = normalize_checked(reading, facts, state)
            state = outcome.state
            if outcome.payload is None:
                skipped.append({"index": index, "reason": outcome.reason})
            else:
                payloads.append(outcome.payload)
        assert self.publisher is not None
        try:
            for payload in payloads:
                await self.publisher.publish(payload)
        except Exception:  # noqa: BLE001 - broker down: keep the old state so the sender can retry the same push
            logger.warning("webhook publish failed household=%s", row.household_id, exc_info=True)
            raise ConnectorUnavailable("Could not queue the readings; retry shortly") from None
        count_published("webhook", len(payloads))
        for item in skipped:
            count_skipped("webhook", item["reason"])
        row.counter_state = state.model_dump(mode="json")
        if payloads:
            row.last_success_at = utcnow()
            row.capabilities = Capabilities.from_reading(readings[-1]).model_dump()
            row.status = STATUS_ACTIVE
            row.last_error = None
            row.consecutive_failures = 0
        await self.db.flush()
        return {"accepted": len(payloads), "skipped": skipped}
