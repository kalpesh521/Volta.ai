"""
Adapter registry and the provider catalogue the API shows to the user.

Native adapters: SolarEdge (cloud API), Fronius (local Solar API v1), and the webhook push. Growatt and Huawei
FusionSolar are listed so the onboarding brand maps to something, but they are NOT implemented: their entries are
`available: false` and point the user to the webhook option. Nothing is faked for them.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from app.connectors.adapters.fronius import FroniusAdapter
from app.connectors.adapters.solaredge import SolarEdgeAdapter
from app.connectors.adapters.webhook import WebhookAdapter
from app.connectors.contracts import InverterAdapter


@dataclass(frozen=True)
class CredentialField:
    name: str
    label: str
    secret: bool
    help: str


@dataclass(frozen=True)
class ProviderInfo:
    provider: str
    label: str
    fields: list[CredentialField] = field(default_factory=list)
    min_poll_interval_s: int = 0
    supports_polling: bool = False
    available: bool = True
    note: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_WEBHOOK_NOTE = (
    "A native connector for this brand is not available yet. Choose \"Webhook (push)\" and have your installer or a "
    "local device send readings to the URL Volta gives you."
)

PROVIDERS: tuple[ProviderInfo, ...] = (
    ProviderInfo(
        provider="solaredge",
        label="SolarEdge (Monitoring API)",
        fields=[
            CredentialField("site_id", "Site ID", False, "The number in your SolarEdge monitoring portal URL."),
            CredentialField("api_key", "API key", True, "Monitoring portal → Admin → Site Access → API Access."),
        ],
        min_poll_interval_s=SolarEdgeAdapter.min_poll_interval_s,
        supports_polling=True,
        note="SolarEdge allows 300 requests a day per site, so data refreshes every 10 minutes.",
    ),
    ProviderInfo(
        provider="fronius",
        label="Fronius (local Solar API)",
        fields=[
            CredentialField(
                "host", "Inverter address", False,
                "IP or host name (optionally :port) where Volta's server can reach the inverter, e.g. via your relay.",
            ),
        ],
        min_poll_interval_s=FroniusAdapter.min_poll_interval_s,
        supports_polling=True,
        note=(
            "The Fronius Solar API is only on your home network: Volta's server must be able to reach the address "
            "(relay, VPN or port forward). Otherwise use the webhook option."
        ),
    ),
    ProviderInfo(
        provider="webhook",
        label="Webhook (push)",
        fields=[],
        supports_polling=False,
        note="Your device POSTs readings (JSON) to a private URL shown once after you connect.",
    ),
    ProviderInfo(provider="growatt", label="Growatt", available=False, note=_WEBHOOK_NOTE),
    ProviderInfo(provider="huawei", label="Huawei FusionSolar", available=False, note=_WEBHOOK_NOTE),
)

_BY_NAME = {info.provider: info for info in PROVIDERS}


def provider_info(provider: str) -> ProviderInfo | None:
    return _BY_NAME.get(provider)


def get_adapter(provider: str) -> InverterAdapter:
    """A fresh adapter for an available provider. Raises KeyError for unknown or not-implemented ones."""
    if provider == "solaredge":
        return _SOLAREDGE
    if provider == "fronius":
        return FroniusAdapter()
    if provider == "webhook":
        return WebhookAdapter()
    raise KeyError(provider)


# One shared instance: it remembers per site when it last called the rate-limited overview endpoint.
_SOLAREDGE = SolarEdgeAdapter()
