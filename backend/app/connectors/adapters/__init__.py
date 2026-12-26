"""
Adapter registry and the provider catalogue the API shows to the user.

Native adapters: SolarEdge (cloud API), Fronius (local Solar API v1), Growatt (OpenAPI v1, cloud), Huawei FusionSolar
(Northbound API, cloud) and the webhook push. Provider ids match the onboarding brands (`InverterBrand`).

A credential field with `required=False` may be left empty (the adapter then picks the only plant / device).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from app.connectors.adapters.fronius import FroniusAdapter
from app.connectors.adapters.growatt import GrowattAdapter
from app.connectors.adapters.huawei import HuaweiAdapter
from app.connectors.adapters.solaredge import SolarEdgeAdapter
from app.connectors.adapters.webhook import WebhookAdapter
from app.connectors.contracts import InverterAdapter


@dataclass(frozen=True)
class CredentialField:
    name: str
    label: str
    secret: bool
    help: str
    required: bool = True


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
    ProviderInfo(
        provider="growatt",
        label="Growatt",
        fields=[
            CredentialField(
                "token", "API token", True,
                "Your Growatt OpenAPI token. Ask Growatt support or your installer to issue one for your account.",
            ),
            CredentialField(
                "server", "Server", False,
                "Leave empty for openapi.growatt.com. China: openapi-cn.growatt.com, North America: "
                "openapi-us.growatt.com, Australia / New Zealand: openapi-au.growatt.com.",
                required=False,
            ),
            CredentialField(
                "plant_id", "Plant ID", False,
                "Only needed if your account has more than one plant: the plant's number in the Growatt portal.",
                required=False,
            ),
            CredentialField(
                "device_sn", "Inverter serial number", False,
                "Only needed if the plant has more than one inverter: the serial number on the inverter label.",
                required=False,
            ),
        ],
        min_poll_interval_s=GrowattAdapter.min_poll_interval_s,
        supports_polling=True,
        note=(
            "Growatt allows one data request every 5 minutes, so data refreshes every 6 minutes. Values are shown as "
            "the Growatt cloud reports them."
        ),
    ),
    ProviderInfo(
        provider="huawei",
        label="Huawei FusionSolar",
        fields=[
            CredentialField(
                "region", "FusionSolar address", False,
                "The address you log in at, e.g. eu5.fusionsolar.huawei.com (or just eu5).",
            ),
            CredentialField(
                "username", "API user name", False,
                "A Northbound API account, created in FusionSolar under System > Company Management > "
                "Northbound Management (your installer can create it).",
            ),
            CredentialField("system_code", "System code", True, "The password of that API account."),
            CredentialField(
                "station_code", "Plant code", False,
                "Only needed if the API account sees more than one plant (e.g. NE=12345678).",
                required=False,
            ),
        ],
        min_poll_interval_s=HuaweiAdapter.min_poll_interval_s,
        supports_polling=True,
        # Built and tested on documented fixtures, but Huawei's docs do not say which sign of the meter and battery
        # power means import/export and charge/discharge, and FusionSolar reports no home load. Without them every
        # reading is skipped (one balance equation cannot give two unknowns), so the provider stays hidden until the
        # two sign constants in huawei.py are confirmed on a real plant.
        available=False,
        note=(
            "Coming soon: the Huawei connector is waiting for a check on a real FusionSolar plant. Until then choose "
            "\"Webhook (push)\" and have your installer or a local device send readings to the URL Volta gives you."
        ),
    ),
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
    if provider == "growatt":
        return _GROWATT
    if provider == "huawei":
        return _HUAWEI
    if provider == "webhook":
        return WebhookAdapter()
    raise KeyError(provider)


# Shared instances: SolarEdge remembers per site when it last called the rate-limited overview endpoint; Growatt and
# Huawei cache plant / device discovery, the Huawei session token and the last reading (rate limits of 5 minutes).
_SOLAREDGE = SolarEdgeAdapter()
_GROWATT = GrowattAdapter()
_HUAWEI = HuaweiAdapter()
