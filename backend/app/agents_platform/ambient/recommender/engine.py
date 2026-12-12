"""
Recommender engine (pure: no database, no network, no model, no clock of its own).

Input: the Forecast agent's facts, the Optimizer agent's facts (only if the plan tier allows that agent) and a summary
of recent history. Output: at most three ranked recommendations.

Rules, in the order they are applied (each is covered by a test):

1. **Candidates.** Each rule reads numbers the engines already computed and writes deterministic wording from them.
   A candidate whose numbers are missing or below its threshold is not produced. Two rules are also gated on the home
   (`HomeTraits`), because otherwise they fire every day with nothing to gain: the evening-shortfall tip needs a battery
   or a time-of-day tariff, and the self-consumption tip needs export to be worth less than retail (net billing, zero
   export or ToD), never plain net metering or gross metering. Unknown traits keep both off. The use-the-surplus tip
   is valued by the shared Bill & Tariff engine on the home's table when there is one (net metering: about 0, so it is
   dropped) and otherwise gated on the same traits, with no rupee claim.
2. **Plan tier.** Candidates backed by the optimizer are dropped unless `optimizer_allowed`. The caller does not run the
   optimizer for a free home, and this gate drops its output even if it was passed in (defence in depth).
3. **Dedupe.** A candidate whose key was issued recently (`recent_keys`) is dropped, and two candidates with the same key
   collapse to the better one. This happens *before* the cap so the three slots go to fresh advice.
4. **Rank.** Items with a rupee estimate come before kWh-only items; inside each group the larger impact first; then a
   fixed kind order and the key, so the order never depends on input order. The two groups are not mixed by a made-up
   exchange rate.
5. **Cap.** At most `max_items` (never more than 3).

The dedupe key is the hash of the advice's *kind and subject* (for example the appliance and the time of day), never of
the numbers, so "run the washing machine at 11:00" is the same advice tomorrow even if it saves a little more or less.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

from app.agents_platform.agents.bill_tariff.savings import DayEnergy, self_use_value
from app.agents_platform.ambient.history import DayTotals
from app.agents_platform.ambient.recommender.models import (
    MAX_BODY_CHARS,
    MAX_RECOMMENDATIONS,
    MAX_TITLE_CHARS,
    OPTIMIZER_KINDS,
    Candidate,
    HistorySummary,
    HomeTraits,
    Impact,
    Kind,
    Ranked,
    RecommendationSet,
    RecommenderInputs,
    Source,
)

PLAN_HOURS = 24  # forecast and optimizer advice is about the next 24 hours
PLAN_VALIDITY = timedelta(hours=PLAN_HOURS)
HISTORY_VALIDITY = timedelta(hours=72)
_KIND_ORDER = {kind: index for index, kind in enumerate(Kind)}


@dataclass(frozen=True)
class Thresholds:
    min_savings_inr: float = 2.0  # a shifted appliance must save at least this much to be worth a notification
    min_surplus_kwh: float = 1.0
    min_evening_deficit_kwh: float = 1.0
    min_battery_discharge_kwh: float = 0.5
    cloudy_ratio: float = 0.7  # forecast at or below this share of the recent daily average
    cloudy_min_avg_solar_kwh: float = 2.0
    min_export_share_percent: float = 30.0
    min_avg_export_kwh: float = 1.5


DEFAULT_THRESHOLDS = Thresholds()


def dedupe_key(kind: Kind, subject: str) -> str:
    return hashlib.sha256(f"{kind.value}|{subject}".encode()).hexdigest()[:32]


def summarise_history(days: Sequence[DayTotals]) -> HistorySummary | None:
    rows = [d for d in days if d.reading_count > 0]
    if not rows:
        return None
    n = len(rows)
    return HistorySummary(
        days=n,
        avg_solar_kwh=sum(d.solar_kwh for d in rows) / n,
        avg_consumption_kwh=sum(d.consumption_kwh for d in rows) / n,
        avg_import_kwh=sum(d.import_kwh for d in rows) / n,
        avg_export_kwh=sum(d.export_kwh for d in rows) / n,
    )


# --------------------------------------------------------------------------------------- candidates


def _hhmm(label: object) -> str:
    """'2026-11-15T11:00+05:30' -> '11:00'. A label that is already 'HH:MM' (optimizer) is returned as is."""
    text = str(label)
    return text[11:16] if "T" in text else text.split(" ")[0]


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _estimate_note(unverified: bool) -> str:
    return " This is an estimate: the tariff used is not an official tariff order." if unverified else ""


def _optimizer_candidates(inputs: RecommenderInputs, t: Thresholds) -> list[Candidate]:
    facts = inputs.optimizer or {}
    if facts.get("status") == "infeasible" or not facts:
        return []
    tariff = facts.get("tariff") or {}
    unverified = tariff.get("tariff_verified") is not True  # unknown counts as unverified
    out: list[Candidate] = []
    valid_from, valid_until = inputs.now, inputs.now + PLAN_VALIDITY

    for appliance in facts.get("appliances") or []:
        saves = appliance.get("saves_inr")
        if (
            not appliance.get("placed")
            or appliance.get("critical")
            or not appliance.get("shifted")
            or not isinstance(saves, (int, float))
            or saves < t.min_savings_inr
        ):
            continue
        name, start, preferred = str(appliance["name"]), str(appliance["start"]), str(appliance["preferred_start"])
        body = (
            f"Run the {name} at {start} instead of {preferred}. "
            f"Over the next {PLAN_HOURS} hours this saves about {saves:.0f} INR.{_estimate_note(unverified)}"
        )
        out.append(
            Candidate(
                kind=Kind.SHIFT_APPLIANCE,
                source=Source.OPTIMIZER,
                title=_clip(f"Run the {name} at {start}", MAX_TITLE_CHARS),
                body=_clip(body, MAX_BODY_CHARS),
                impact=Impact(savings_inr=float(saves), unverified=unverified, basis="optimizer plan for the next 24 hours"),
                dedupe_key=dedupe_key(Kind.SHIFT_APPLIANCE, f"{name.lower()}@{_hhmm(start)}"),
                valid_from=valid_from,
                valid_until=valid_until,
                facts={"appliance": dict(appliance), "tariff_verified": not unverified, "horizon_hours": PLAN_HOURS},
            )
        )

    battery = facts.get("battery") or {}
    discharge = battery.get("discharge_windows") or []
    discharged = battery.get("discharged_kwh")
    peak_price = (facts.get("price") or {}).get("max_import_inr_per_kwh")
    if discharge and isinstance(discharged, (int, float)) and discharged >= t.min_battery_discharge_kwh and peak_price is not None:
        window = str(max(discharge, key=lambda w: w.get("kwh", 0)).get("window"))
        body = (
            f"Keep your battery charge for {window}. It can supply about {discharged:.1f} kWh then, "
            f"when grid power costs up to {peak_price:.1f} INR per kWh.{_estimate_note(unverified)}"
        )
        out.append(
            Candidate(
                kind=Kind.BATTERY_EVENING_PEAK,
                source=Source.OPTIMIZER,
                title=_clip(f"Keep battery charge for {window}", MAX_TITLE_CHARS),
                body=_clip(body, MAX_BODY_CHARS),
                impact=Impact(energy_kwh=float(discharged), unverified=unverified, basis="optimizer plan for the next 24 hours"),
                dedupe_key=dedupe_key(Kind.BATTERY_EVENING_PEAK, "evening"),
                valid_from=valid_from,
                valid_until=valid_until,
                facts={
                    "discharged_kwh": discharged,
                    "window": window,
                    "max_import_inr_per_kwh": peak_price,
                    "tariff_verified": not unverified,
                },
            )
        )
    return out


def surplus_value_inr(home: HomeTraits | None, history: HistorySummary | None, surplus_kwh: float) -> float | None:
    """
    What using `surplus_kwh` of tomorrow's solar surplus at home is worth, from the shared Bill & Tariff engine
    (`bill_tariff.savings.self_use_value`) on the home's table and its recent typical day. None when the home has no
    tariff or no history to price at the margin of.
    """
    if home is None or home.tariff is None or history is None:
        return None
    day = DayEnergy.of(
        solar=history.avg_solar_kwh, load=history.avg_consumption_kwh,
        imported=history.avg_import_kwh, exported=history.avg_export_kwh,
    )
    value = self_use_value(day, Decimal(str(surplus_kwh)), home.tariff, sanctioned_load_kw=home.sanctioned_load_kw)
    return float(value)


def _use_surplus(inputs: RecommenderInputs, surplus: Mapping[str, Any], t: Thresholds) -> Candidate | None:
    """
    Gated on what it is worth. With a tariff and history, the engine values it and the tip fires only when that clears
    `min_savings_inr`: under net metering export already offsets import 1:1, so it is worth about nothing and is not
    sent. Without them it falls back to the home's traits (export worth less than retail), with no rupee claim.
    """
    kwh = float(surplus["surplus_kwh"])
    value = surplus_value_inr(inputs.home, inputs.history, kwh)
    if value is None and (inputs.home is None or not inputs.home.self_consumption_pays):
        return None
    if value is not None and value < t.min_savings_inr:
        return None
    start, end = _hhmm(surplus["start"]), _hhmm(surplus["end"])
    window = {"start": start, "end": end, "surplus_kwh": surplus["surplus_kwh"]}
    body = (
        f"Solar should be more than your home needs from {start} to {end}, a surplus of about "
        f"{kwh:.1f} kWh. Run heavy appliances such as the washing machine in that window."
    )
    if value is None:
        impact = Impact(energy_kwh=kwh, basis="solar forecast for the next 24 hours")
        facts: dict[str, Any] = {"surplus_window": window}
    else:
        table = inputs.home.tariff  # type: ignore[union-attr]
        unverified = not table.verified
        body += f" On your tariff that saves about {value:.0f} INR.{_estimate_note(unverified)}"
        impact = Impact(
            energy_kwh=kwh, savings_inr=value, unverified=unverified,
            basis="solar forecast for the next 24 hours, priced on your tariff against your recent days",
        )
        facts = {
            "surplus_window": window, "saves_inr": value, "tariff_verified": not unverified,
            "export_settlement": table.export.mode, "history_days": inputs.history.days,  # type: ignore[union-attr]
        }
    return Candidate(
        kind=Kind.USE_SURPLUS,
        source=Source.FORECAST,
        title=f"Use the solar surplus from {start}",
        body=_clip(body, MAX_BODY_CHARS),
        impact=impact,
        dedupe_key=dedupe_key(Kind.USE_SURPLUS, start[:2]),
        valid_from=inputs.now,
        valid_until=inputs.now + PLAN_VALIDITY,
        facts=facts,
    )


def _forecast_candidates(inputs: RecommenderInputs, t: Thresholds) -> list[Candidate]:
    facts = inputs.forecast or {}
    if not facts:
        return []
    out: list[Candidate] = []
    valid_from, valid_until = inputs.now, inputs.now + PLAN_VALIDITY

    surplus = facts.get("surplus_window")
    if isinstance(surplus, Mapping) and isinstance(surplus.get("surplus_kwh"), (int, float)) and surplus["surplus_kwh"] >= t.min_surplus_kwh:
        candidate = _use_surplus(inputs, surplus, t)
        if candidate is not None:
            out.append(candidate)

    deficit = facts.get("evening_deficit")
    if (
        inputs.home is not None
        and inputs.home.evening_use_matters
        and isinstance(deficit, Mapping) and isinstance(deficit.get("deficit_kwh"), (int, float)) and deficit["deficit_kwh"] >= t.min_evening_deficit_kwh
    ):
        start, end = _evening_window(deficit.get("window"))
        body = (
            f"Between {start} and {end} your home may need about {deficit['deficit_kwh']:.1f} kWh more than solar provides. "
            "Avoid starting heavy appliances in the evening."
        )
        out.append(
            Candidate(
                kind=Kind.EVENING_SHORTFALL,
                source=Source.FORECAST,
                title="Go easy on heavy appliances this evening",
                body=_clip(body, MAX_BODY_CHARS),
                impact=Impact(energy_kwh=float(deficit["deficit_kwh"]), basis="solar and load forecast for this evening"),
                dedupe_key=dedupe_key(Kind.EVENING_SHORTFALL, "evening"),
                valid_from=valid_from,
                valid_until=valid_until,
                # The window is in the wording, so it is in the facts too: the grounding check verifies clock times.
                facts={"evening_deficit": {"deficit_kwh": deficit["deficit_kwh"], "window": f"{start}-{end}"}},
            )
        )

    forecast_kwh = facts.get("solar_kwh_next_24h")
    history = inputs.history
    if (
        isinstance(forecast_kwh, (int, float))
        and history is not None
        and history.avg_solar_kwh >= t.cloudy_min_avg_solar_kwh
        and forecast_kwh <= history.avg_solar_kwh * t.cloudy_ratio
    ):
        shortfall = round(history.avg_solar_kwh - forecast_kwh, 1)
        avg = round(history.avg_solar_kwh, 1)
        body = (
            f"Less sun is expected: about {forecast_kwh:.1f} kWh in the next {PLAN_HOURS} hours, against your recent average of "
            f"{avg:.1f} kWh a day. Keep heavy appliances for when the sun is out and expect to use more grid power."
        )
        out.append(
            Candidate(
                kind=Kind.CLOUDY_DAY,
                source=Source.FORECAST,
                title="A cloudier day is coming",
                body=_clip(body, MAX_BODY_CHARS),
                impact=Impact(energy_kwh=shortfall, basis="solar forecast against your recent daily average"),
                dedupe_key=dedupe_key(Kind.CLOUDY_DAY, "next24h"),
                valid_from=valid_from,
                valid_until=valid_until,
                facts={"solar_kwh_next_24h": forecast_kwh, "recent_avg_solar_kwh": avg, "shortfall_kwh": shortfall, "horizon_hours": PLAN_HOURS},
            )
        )
    return out


def _history_candidates(inputs: RecommenderInputs, t: Thresholds) -> list[Candidate]:
    h = inputs.history
    if h is None or h.days < 2 or inputs.home is None or not inputs.home.self_consumption_pays:
        return []
    share = h.export_share_percent
    if share is None or share < t.min_export_share_percent or h.avg_export_kwh < t.min_avg_export_kwh:
        return []
    share_r, export_r = round(share), round(h.avg_export_kwh, 1)
    body = (
        f"Over your last {h.days} days with data you sent about {share_r}% of your solar ({export_r} kWh a day) to the grid. "
        "Running appliances in the middle of the day uses more of it at home."
    )
    return [
        Candidate(
            kind=Kind.RAISE_SELF_CONSUMPTION,
            source=Source.HISTORY,
            title="Use more of your own solar",
            body=_clip(body, MAX_BODY_CHARS),
            impact=Impact(energy_kwh=export_r, basis=f"average of your last {h.days} days with data"),
            dedupe_key=dedupe_key(Kind.RAISE_SELF_CONSUMPTION, "export_share"),
            valid_from=inputs.now,
            valid_until=inputs.now + HISTORY_VALIDITY,
            facts={"export_share_percent": share_r, "avg_export_kwh": export_r, "days": h.days},
        )
    ]


def build_candidates(inputs: RecommenderInputs, thresholds: Thresholds = DEFAULT_THRESHOLDS) -> list[Candidate]:
    return [
        *_optimizer_candidates(inputs, thresholds),
        *_forecast_candidates(inputs, thresholds),
        *_history_candidates(inputs, thresholds),
    ]


# --------------------------------------------------------------------------------------- selection


def _magnitude(c: Candidate) -> float:
    return c.impact.savings_inr if c.impact.savings_inr is not None else (c.impact.energy_kwh or 0.0)


def _sort_key(c: Candidate) -> tuple[Any, ...]:
    return (c.impact.savings_inr is None, -_magnitude(c), _KIND_ORDER[c.kind], c.dedupe_key)


def recommend(inputs: RecommenderInputs, thresholds: Thresholds = DEFAULT_THRESHOLDS) -> RecommendationSet:
    candidates = build_candidates(inputs, thresholds)

    allowed = [c for c in candidates if inputs.optimizer_allowed or c.kind not in OPTIMIZER_KINDS]
    dropped_by_tier = len(candidates) - len(allowed)

    best: dict[str, Candidate] = {}
    for c in sorted(allowed, key=_sort_key):
        if c.dedupe_key in inputs.recent_keys or c.dedupe_key in best:
            continue
        best[c.dedupe_key] = c
    dropped_as_duplicate = len(allowed) - len(best)

    ranked = sorted(best.values(), key=_sort_key)
    cap = max(0, min(inputs.max_items, MAX_RECOMMENDATIONS))
    kept = ranked[:cap]
    return RecommendationSet(
        items=tuple(Ranked(rank=i, candidate=c) for i, c in enumerate(kept, start=1)),
        considered=len(candidates),
        dropped_by_tier=dropped_by_tier,
        dropped_as_duplicate=dropped_as_duplicate,
        dropped_by_cap=len(ranked) - len(kept),
    )


_WINDOW = re.compile(r"(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})")


def _evening_window(window: object) -> tuple[str, str]:
    """The forecast's evening window ("18:00-23:00 local"), or the usual evening when it gives none."""
    found = _WINDOW.search(window) if isinstance(window, str) else None
    return (found.group(1), found.group(2)) if found else ("18:00", "23:00")
