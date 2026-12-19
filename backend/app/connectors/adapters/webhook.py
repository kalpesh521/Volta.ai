"""
Webhook (push): the customer's or installer's device POSTs readings to `POST /energy/connectors/webhook/{token}`.

Body: one `PartialReading`-shaped JSON object or a list of them, canonical names and units (kW, kWh, %):

    {"timestamp": "2026-12-19T10:15:00+05:30", "solar_power_kw": 3.2, "home_load_power_kw": 1.1,
     "grid_export_power_kw": 2.1, "battery_soc_percent": 64}

Anything not reported is simply left out (the normalizer derives what physics allows). Keys we do not model are kept
under `vendor_extra` (JSON scalars only) instead of being rejected, so a device that sends more fields still works.
This is also the path for brands without a native connector yet (Growatt, Huawei FusionSolar, others).
"""
from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.connectors.adapters._http import scalar_extras
from app.connectors.contracts import AdapterError, PartialReading

MAX_READINGS_PER_PUSH = 100
_FIELDS = set(PartialReading.model_fields) - {"vendor_extra"}


class WebhookParseError(ValueError):
    """The pushed body is not a reading or a list of readings. The message names the field, never echoes values."""


def parse_readings(body: Any) -> list[PartialReading]:
    items = body if isinstance(body, list) else [body]
    if not items:
        raise WebhookParseError("send one reading or a non-empty list of readings")
    if len(items) > MAX_READINGS_PER_PUSH:
        raise WebhookParseError(f"at most {MAX_READINGS_PER_PUSH} readings per request")
    readings: list[PartialReading] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise WebhookParseError(f"reading {index} is not a JSON object")
        known = {k: v for k, v in item.items() if k in _FIELDS}
        extra = item.get("vendor_extra") if isinstance(item.get("vendor_extra"), dict) else {}
        extra = {**scalar_extras(extra, set()), **scalar_extras(item, _FIELDS | {"vendor_extra"})}
        try:
            readings.append(PartialReading.model_validate({**known, "vendor_extra": dict(list(extra.items())[:50])}))
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else {}
            field = ".".join(str(p) for p in first.get("loc", ())) or "body"
            raise WebhookParseError(f"reading {index}: {field}: {first.get('msg', 'invalid')}") from None
    return sorted(readings, key=lambda r: r.timestamp)


class WebhookAdapter:
    provider = "webhook"
    min_poll_interval_s = 0

    async def fetch_latest(self, credentials: dict[str, Any]) -> list[PartialReading]:
        raise AdapterError("Webhook connections are push-only; nothing to poll", retryable=False)
