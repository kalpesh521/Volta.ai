"""Typed contracts of the Recommender: what a recommendation is, what the engine reads, what it returns."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from app.agents_platform.agents.bill_tariff.models import TariffTable

MAX_RECOMMENDATIONS = 3  # the hard cap per home and run; settings can only lower it
MAX_TITLE_CHARS = 120
MAX_BODY_CHARS = 400


class Kind(StrEnum):
    """Closed set. Each kind says which engine its numbers came from, which decides who may receive it."""

    SHIFT_APPLIANCE = "shift_appliance"  # optimizer
    BATTERY_EVENING_PEAK = "battery_evening_peak"  # optimizer
    USE_SURPLUS = "use_surplus"  # forecast
    EVENING_SHORTFALL = "evening_shortfall"  # forecast
    CLOUDY_DAY = "cloudy_day"  # forecast + history
    RAISE_SELF_CONSUMPTION = "raise_self_consumption"  # history


# Backed by the optimizer, so they follow the plan-tier rule for the optimizer agent (`AI_PLUS_ONLY_AGENTS`).
OPTIMIZER_KINDS = frozenset({Kind.SHIFT_APPLIANCE, Kind.BATTERY_EVENING_PEAK})


class Status(StrEnum):
    NEW = "new"
    SEEN = "seen"
    DISMISSED = "dismissed"
    ACTED = "acted"


class Source(StrEnum):
    OPTIMIZER = "optimizer"
    FORECAST = "forecast"
    HISTORY = "history"


@dataclass(frozen=True)
class Impact:
    """
    What following the advice is worth, as the engines estimated it.

    `unverified` is true when a rupee figure (or a price) rests on a tariff table that is not an official tariff order.
    The shipped tables are illustrative (`verified: false`), so every optimizer-backed item carries it today.
    """

    energy_kwh: float | None = None
    savings_inr: float | None = None
    unverified: bool = False
    basis: str = ""

    def to_json(self) -> dict[str, Any]:
        return {"energy_kwh": self.energy_kwh, "savings_inr": self.savings_inr, "unverified": self.unverified, "basis": self.basis}


@dataclass(frozen=True)
class Candidate:
    kind: Kind
    source: Source
    title: str
    body: str  # deterministic wording; every number in it is in `facts`
    impact: Impact
    dedupe_key: str
    valid_from: datetime
    valid_until: datetime
    facts: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Ranked:
    rank: int
    candidate: Candidate


@dataclass(frozen=True)
class HistorySummary:
    """Recent days with data, averaged per day. Built from `DayTotals`; see `engine.summarise_history`."""

    days: int
    avg_solar_kwh: float
    avg_consumption_kwh: float
    avg_import_kwh: float
    avg_export_kwh: float

    @property
    def export_share_percent(self) -> float | None:
        if self.avg_solar_kwh <= 0:
            return None
        return min(100.0, self.avg_export_kwh / self.avg_solar_kwh * 100.0)


class ExportSettlement(StrEnum):
    """How the DISCOM settles exported units, which decides what a kWh kept at home is worth."""

    NET_METERING = "net_metering"  # export offsets import 1:1 at retail: keeping a unit at home earns nothing extra
    NET_BILLING = "net_billing"  # export paid at a feed-in rate below retail
    GROSS = "gross"  # all generation sold at a feed-in rate; the home buys everything it uses
    NO_EXPORT = "no_export"  # zero export: surplus is curtailed
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class HomeTraits:
    """
    What the home is, as far as advice goes. Rules whose value depends on it are gated here, so a home is never told
    to do something that cannot save it anything. Unknown traits (`None` in the inputs) switch those rules off.
    """

    battery_present: bool = False
    tod_tariff: bool = False  # the tariff prices hours differently (time-of-day bands)
    export: ExportSettlement = ExportSettlement.UNKNOWN
    # The table the home is priced on (its own tariff settings, else the flagged fallback), so advice that claims rupees
    # is valued by the shared Bill & Tariff engine. None: no tariff known, so no rupee value is claimed.
    tariff: TariffTable | None = None
    sanctioned_load_kw: Decimal | None = None

    @property
    def evening_use_matters(self) -> bool:
        """Evening grid use only costs more than daytime use with a battery to bridge it or a ToD tariff to price it."""
        return self.battery_present or self.tod_tariff

    @property
    def self_consumption_pays(self) -> bool:
        """
        A unit used at home is worth more than a unit exported only when export earns less than retail: net billing,
        zero export, or a ToD tariff (export credited off-peak, import bought on-peak). Under plain net metering export
        offsets import one for one, and under gross metering every unit is sold anyway, so moving load cannot save money.
        """
        return self.tod_tariff or self.export in (ExportSettlement.NET_BILLING, ExportSettlement.NO_EXPORT)


@dataclass(frozen=True)
class RecommenderInputs:
    now: datetime  # timezone-aware
    forecast: Mapping[str, Any] | None  # the forecast agent's facts
    optimizer: Mapping[str, Any] | None  # the optimizer agent's facts (None when not run)
    history: HistorySummary | None
    optimizer_allowed: bool  # the plan-tier verdict for the optimizer agent
    recent_keys: frozenset[str] = frozenset()  # dedupe keys issued within the dedupe window
    max_items: int = MAX_RECOMMENDATIONS
    home: HomeTraits | None = None  # None: unknown, so the rules gated on it do not fire


@dataclass(frozen=True)
class RecommendationSet:
    items: tuple[Ranked, ...]
    considered: int  # candidates the rules produced
    dropped_by_tier: int
    dropped_as_duplicate: int
    dropped_by_cap: int
