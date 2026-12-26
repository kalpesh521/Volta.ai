"""
Deterministic alert rules for one home: thresholds, the per-home alert state, and one pure evaluation step.

`evaluate_home(profile, observation, state, now)` is called every minute by the alert worker (`app/workers/alerts.py`) and
once by the "Check now" button (`POST /assistant/notifications/scan`). It returns the alerts that start *now* and the new
state; saving and delivering them is `notifications/deliver.py`'s job.

Why a state machine and not a level check: a level check fires every tick while a condition holds (low battery every night
on a hybrid home, again after every "mark as read"). Each alert here is

* **sustained**: the condition must hold for `sustain` seconds of readings before it fires (a 2-second voltage dip is not
  an alert; ten minutes of 260 V is),
* **latched**: once fired it does not fire again until the condition has *cleared* by a margin (hysteresis), and
* **cooled down**: even when cleared and true again, not more often than its cooldown.

The state is a small JSON document per home (`home_alert_states`), so a restart or a second worker continues where the
first one stopped.

India-specific numbers: grid supply is 230 V ±10 % (207-253 V) and 50 Hz (49.5-50.5 Hz, IEGC band); exceeding the
sanctioned load is what DISCOMs penalise; the household's calendar day is IST unless the reading says otherwise.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field

from app.agents_platform.agents.forecast.solar import solar_position
from app.modules.assistant.domain.freshness import is_connector_source, stale_threshold_seconds

Priority = Literal["critical", "warning", "info"]
Category = Literal["alert", "update"]

DEFAULT_TIMEZONE = "Asia/Kolkata"
# Geographic centre of India: the sun-position fallback for a home whose readings carry no coordinates. Sunrise there is
# within about 40 minutes of any Indian city, and inverter_offline waits 15 minutes and 5 degrees of sun on top of that.
INDIA_CENTRE = (22.0, 79.0)

# ---- thresholds, defined once -----------------------------------------------------------------------------------------
GRID_OUTAGE_STATES = frozenset({"outage", "off", "disconnected", "islanded", "down", "offline", "unavailable"})
UNHEALTHY_DATA_QUALITY = frozenset({"missing", "disconnected", "degraded"})

STALE_AFTER_SECONDS = 300  # a simulator reading older than this says nothing about "now" (see `_stale_after`)
INVERTER_OFFLINE_AFTER_SECONDS = 900
INVERTER_AWAKE_ELEVATION_DEG = 5.0  # inverters wake on irradiance, not at the astronomical sunrise

LOW_BATTERY_MARGIN_PERCENT = 5.0  # critical: grid unavailable and SoC within this many points of the reserve
LOW_BATTERY_REARM_PERCENT = 5.0  # re-arm only after SoC is this many points above the trigger
LOW_BATTERY_COOLDOWN_SECONDS = 3600
BELOW_RESERVE_MARGIN_PERCENT = 5.0  # info: grid available but SoC this far *below* the reserve (BMS or setting problem)
BELOW_RESERVE_COOLDOWN_SECONDS = 24 * 3600

HIGH_IMPORT_FRACTION = 0.8  # of the sanctioned load
HIGH_IMPORT_CLEAR_FRACTION = 0.7
HIGH_IMPORT_SUSTAIN_SECONDS = 900
HIGH_IMPORT_COOLDOWN_SECONDS = 3600

GRID_VOLTAGE_MIN_V, GRID_VOLTAGE_MAX_V = 207.0, 253.0
GRID_VOLTAGE_CLEAR_MARGIN_V = 2.0
GRID_VOLTAGE_SUSTAIN_SECONDS = 600
GRID_FREQUENCY_MIN_HZ, GRID_FREQUENCY_MAX_HZ = 49.5, 50.5
GRID_FREQUENCY_CLEAR_MARGIN_HZ = 0.1
GRID_FREQUENCY_SUSTAIN_SECONDS = 300
GRID_QUALITY_COOLDOWN_SECONDS = 3600

PERFORMANCE_RATIO = 0.75  # irradiance x kWp -> AC kW for a typical Indian rooftop (heat, soiling, wiring, inverter)
SOLAR_LOW_RATIO = 0.5  # actual / expected below this ...
SOLAR_LOW_CLEAR_RATIO = 0.6
SOLAR_LOW_SUSTAIN_SECONDS = 1800  # ... for 30 minutes
SOLAR_LOW_MIN_EXPECTED_FRACTION = 0.15  # only judged when the sun should give at least 15 % of kWp
SOLAR_LOW_COOLDOWN_SECONDS = 3 * 3600

UNDERPERFORMANCE_RATIO = 0.7  # the day's actual kWh below 70 % of expected
UNDERPERFORMANCE_MIN_EXPECTED_KWH = 1.0
MAX_INTEGRATION_GAP_SECONDS = 900  # a longer daytime gap makes the day's expected kWh unreliable

SENSOR_OFFLINE_SUSTAIN_SECONDS = 300
DAILY_SUMMARY_HOUR = 20  # local time; once per day
# The daily summary is built from the day's stored ticks (`daily_summary_draft`), never from the reading's "today"
# counters alone, which the producer keeps in memory and resets when it restarts. Below this much covered time there is
# nothing honest to summarise; below `SUMMARY_COMPLETE_COVERAGE` of the elapsed day the summary says it is incomplete.
SUMMARY_MIN_COVERED_MINUTES = 60
SUMMARY_COMPLETE_COVERAGE = 0.9  # the same bar as `energy.daily_aggregate.PARTIAL_COVERAGE_THRESHOLD`
# A "today" counter that drops by more than this within one local day was reset (producer restart), not consumed.
COUNTER_RESET_TOLERANCE_KWH = 0.05

PRIORITY_BY_KIND: dict[str, Priority] = {
    "low_battery": "critical",
    "grid_outage": "critical",
    "inverter_fault": "critical",
    "high_grid_import": "warning",
    "solar_generation_low": "warning",
    "sensor_offline": "warning",
    "inverter_offline": "warning",
    "underperformance": "warning",
    "grid_voltage_out_of_band": "warning",
    "grid_frequency_out_of_band": "warning",
    "device_command_failed": "warning",
    "device_command_applied_late": "warning",
    "battery_below_reserve": "info",
    "grid_restored": "info",
    "action_waiting_confirmation": "info",
    "daily_energy_summary_ready": "info",
    "automation_suggestion": "info",
    "recommendation_ready": "info",
}

# Feed items, not problems: listed under "Updates" and never counted as active alerts.
UPDATE_KINDS = frozenset({"daily_energy_summary_ready", "recommendation_ready", "automation_suggestion"})

# The alerts this module raises with "one open alert per kind" semantics. A partial unique index on
# home_notifications (household_id, kind) WHERE read_at IS NULL AND kind IN (...) enforces it against concurrent writers;
# kinds outside this set (rule notifications, confirmations) may legitimately have several unread rows.
DEDUPED_ALERT_KINDS = (
    "low_battery",
    "battery_below_reserve",
    "grid_outage",
    "grid_restored",
    "inverter_fault",
    "inverter_offline",
    "sensor_offline",
    "high_grid_import",
    "solar_generation_low",
    "underperformance",
    "grid_voltage_out_of_band",
    "grid_frequency_out_of_band",
)


def priority_for(kind: str) -> Priority:
    return PRIORITY_BY_KIND.get(kind, "info")


def category_for(kind: str) -> Category:
    return "update" if kind in UPDATE_KINDS else "alert"


def is_grid_down(grid_status: str | None) -> bool:
    return (grid_status or "").strip().lower() in GRID_OUTAGE_STATES


def zone_for(name: str | None) -> tzinfo:
    try:
        return ZoneInfo((name or "").strip() or DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


@dataclass(frozen=True)
class AlertDraft:
    kind: str
    title: str
    body: str
    priority: Priority
    dedupe: str = "unread"  # "unread": one open alert per kind; "today": one per local day


def _draft(kind: str, title: str, body: str, *, dedupe: str = "unread") -> AlertDraft:
    return AlertDraft(kind, title, body, priority_for(kind), dedupe)


# ---- inputs ----------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class HomeAlertProfile:
    """What the rules need to know about the installation (from onboarding)."""

    battery_present: bool
    reserve_percent: float
    grid_connected: bool  # False for an off-grid home: no grid alerts at all
    solar_kwp: float
    inverter_kw: float | None = None
    sanctioned_load_kw: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    timezone: str = DEFAULT_TIMEZONE

    @property
    def zone(self) -> tzinfo:
        return zone_for(self.timezone)


@dataclass(frozen=True)
class Observation:
    """The latest reading of the home, flattened. `reading_at` is None when the home has never sent one."""

    reading_at: datetime | None
    data_source: str | None = None  # "simulator" or a connector provider; a polled connector is fresh for longer
    data_quality: str | None = None
    grid_status: str | None = None
    soc_percent: float | None = None
    import_kw: float | None = None
    voltage_v: float | None = None
    frequency_hz: float | None = None
    solar_kw: float | None = None
    curtailed_kw: float = 0.0
    radiation_wm2: float | None = None
    fault_code: str | None = None
    solar_today_kwh: float | None = None
    home_today_kwh: float | None = None


class AlertState(BaseModel):
    """Per-home memory between evaluations. JSON round-trips through `home_alert_states.state`."""

    model_config = ConfigDict(extra="ignore")

    pending: dict[str, datetime] = Field(default_factory=dict)  # kind -> first reading where the condition held
    latched: dict[str, datetime] = Field(default_factory=dict)  # kind -> when it fired; cleared by hysteresis
    last_fired: dict[str, datetime] = Field(default_factory=dict)  # kind -> last firing (cooldowns)
    last_reading_at: datetime | None = None
    # The local day being integrated for underperformance.
    day: date | None = None
    expected_kwh: float = 0.0
    curtailed_kwh: float = 0.0
    day_unreliable: bool = False
    prev_expected_kw: float | None = None
    prev_curtailed_kw: float = 0.0
    prev_solar_today_kwh: float | None = None  # to notice a "today" counter that was reset mid-day
    underperformance_day: date | None = None
    summary_day: date | None = None


# ---- small pure helpers ----------------------------------------------------------------------------------------------
def sun_elevation_deg(at: datetime, profile: HomeAlertProfile) -> float:
    lat, lon = profile.latitude, profile.longitude
    if lat is None or lon is None:
        lat, lon = INDIA_CENTRE
    return solar_position(at, lat, lon).elevation_deg


def expected_solar_kw(radiation_wm2: float | None, profile: HomeAlertProfile) -> float | None:
    """AC power the array should make in this sunlight, clipped at the inverter's rating. None without irradiance."""
    if radiation_wm2 is None or profile.solar_kwp <= 0:
        return None
    kw = profile.solar_kwp * max(0.0, radiation_wm2) / 1000.0 * PERFORMANCE_RATIO
    if profile.inverter_kw:
        kw = min(kw, profile.inverter_kw)
    return kw


def _stale_after(o: Observation) -> int:
    """How old this observation may be and still describe "now": a polled inverter connector reports every 5-15 min."""
    return stale_threshold_seconds(o.data_source, STALE_AFTER_SECONDS)


def low_battery_trigger(reserve_percent: float) -> float:
    return reserve_percent + LOW_BATTERY_MARGIN_PERCENT


def _fmt_duration(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    hours, mins = divmod(minutes, 60)
    if not hours:
        return f"{mins} min"
    return f"{hours} h {mins} min" if mins else f"{hours} h"


@dataclass(frozen=True)
class _Check:
    """One condition at one moment. `active` None means "cannot tell now" (stale or missing data)."""

    kind: str
    active: bool | None
    clear: bool
    at: datetime
    title: str
    body: str
    sustain_seconds: float = 0.0
    cooldown_seconds: float = 0.0


def _step(check: _Check, state: AlertState, now: datetime) -> AlertDraft | None:
    """Advance one latch. Mutates `state` (the caller owns a private copy)."""
    kind = check.kind
    if kind in state.latched:
        if check.active is not None and check.clear:
            del state.latched[kind]
        state.pending.pop(kind, None)
        return None
    if not check.active:
        state.pending.pop(kind, None)
        return None
    since = state.pending.setdefault(kind, check.at)
    if (check.at - since).total_seconds() < check.sustain_seconds:
        return None
    last = state.last_fired.get(kind)
    if last is not None and (now - last).total_seconds() < check.cooldown_seconds:
        return None
    state.pending.pop(kind, None)
    state.latched[kind] = now
    state.last_fired[kind] = now
    return _draft(kind, check.title, check.body)


# ---- the rules -------------------------------------------------------------------------------------------------------
def _battery_checks(p: HomeAlertProfile, o: Observation, fresh: bool, at: datetime) -> list[_Check]:
    if not p.battery_present:
        return []  # an on-grid home reports SoC 0: that is "no battery", not "empty battery"
    soc = o.soc_percent if fresh else None
    grid_unavailable = not p.grid_connected or is_grid_down(o.grid_status)
    trigger = low_battery_trigger(p.reserve_percent)
    below = p.reserve_percent - BELOW_RESERVE_MARGIN_PERCENT
    return [
        _Check(
            "low_battery",
            active=None if soc is None else (grid_unavailable and soc <= trigger),
            clear=soc is not None and soc >= trigger + LOW_BATTERY_REARM_PERCENT,
            at=at,
            title="Battery almost at reserve during a power cut",
            body=(
                f"Battery is at {soc or 0:.0f}% with no grid supply. It stops at your {p.reserve_percent:.0f}% reserve, "
                "so switch off everything except essentials now."
            ),
            cooldown_seconds=LOW_BATTERY_COOLDOWN_SECONDS,
        ),
        _Check(
            "battery_below_reserve",
            active=None if soc is None else (not grid_unavailable and soc <= below),
            clear=soc is not None and soc >= p.reserve_percent,
            at=at,
            title="Battery is below its reserve",
            body=(
                f"Battery is at {soc or 0:.0f}%, under the {p.reserve_percent:.0f}% reserve, while the grid is available. "
                "Check the inverter's battery cut-off setting."
            ),
            cooldown_seconds=BELOW_RESERVE_COOLDOWN_SECONDS,
        ),
    ]


def _grid_checks(p: HomeAlertProfile, o: Observation, fresh: bool, at: datetime) -> list[_Check]:
    if not p.grid_connected:
        return []
    down = is_grid_down(o.grid_status) if fresh else None
    checks = [
        _Check(
            "grid_outage",
            active=down,
            clear=down is False,
            at=at,
            title="Power cut",
            body=(
                "The grid supply is off. Your battery is running the home."
                if p.battery_present
                else "The grid supply is off. Your on-grid inverter switches off during a power cut for line-worker "
                "safety, so there is no solar power until the grid returns."
            ),
        )
    ]
    up = down is False
    sanctioned = p.sanctioned_load_kw or 0.0
    if sanctioned > 0:
        imp = o.import_kw if up else None
        limit = HIGH_IMPORT_FRACTION * sanctioned
        checks.append(
            _Check(
                "high_grid_import",
                active=None if imp is None else imp > limit,
                clear=imp is not None and imp <= HIGH_IMPORT_CLEAR_FRACTION * sanctioned,
                at=at,
                title="Close to your sanctioned load",
                body=(
                    f"The home has drawn over {limit:.1f} kW from the grid for 15 minutes, which is 80% of your "
                    f"{sanctioned:.1f} kW sanctioned load. Staying above it can trip the main breaker or bring a DISCOM "
                    "penalty; spread heavy appliances out."
                ),
                sustain_seconds=HIGH_IMPORT_SUSTAIN_SECONDS,
                cooldown_seconds=HIGH_IMPORT_COOLDOWN_SECONDS,
            )
        )
    volts = o.voltage_v if up and o.voltage_v else None
    high = volts is not None and volts > GRID_VOLTAGE_MAX_V
    checks.append(
        _Check(
            "grid_voltage_out_of_band",
            active=None if volts is None else (volts < GRID_VOLTAGE_MIN_V or volts > GRID_VOLTAGE_MAX_V),
            clear=volts is not None
            and GRID_VOLTAGE_MIN_V + GRID_VOLTAGE_CLEAR_MARGIN_V <= volts <= GRID_VOLTAGE_MAX_V - GRID_VOLTAGE_CLEAR_MARGIN_V,
            at=at,
            title="Grid voltage is too high" if high else "Grid voltage is too low",
            body=(
                f"Grid voltage has been {volts or 0:.0f} V for 10 minutes (normal is 207-253 V). "
                + (
                    "High voltage makes the inverter cut solar output or disconnect. If it keeps happening, ask your "
                    "DISCOM to check the transformer tap."
                    if high
                    else "Low voltage strains motors, pumps and ACs; a stabiliser helps. Report repeated low voltage to "
                    "your DISCOM."
                )
            ),
            sustain_seconds=GRID_VOLTAGE_SUSTAIN_SECONDS,
            cooldown_seconds=GRID_QUALITY_COOLDOWN_SECONDS,
        )
    )
    hz = o.frequency_hz if up and o.frequency_hz else None
    checks.append(
        _Check(
            "grid_frequency_out_of_band",
            active=None if hz is None else (hz < GRID_FREQUENCY_MIN_HZ or hz > GRID_FREQUENCY_MAX_HZ),
            clear=hz is not None
            and GRID_FREQUENCY_MIN_HZ + GRID_FREQUENCY_CLEAR_MARGIN_HZ
            <= hz
            <= GRID_FREQUENCY_MAX_HZ - GRID_FREQUENCY_CLEAR_MARGIN_HZ,
            at=at,
            title="Grid frequency is unstable",
            body=(
                f"Grid frequency has been {hz or 0:.2f} Hz for 5 minutes (normal is 49.5-50.5 Hz). Your inverter may "
                "disconnect from the grid until it settles; nothing to do unless it keeps happening."
            ),
            sustain_seconds=GRID_FREQUENCY_SUSTAIN_SECONDS,
            cooldown_seconds=GRID_QUALITY_COOLDOWN_SECONDS,
        )
    )
    return checks


def _health_checks(
    p: HomeAlertProfile, o: Observation, fresh: bool, at: datetime, now: datetime, judge_gaps: bool = True
) -> list[_Check]:
    quality = (o.data_quality or "").strip().lower()
    unhealthy = quality in UNHEALTHY_DATA_QUALITY
    checks = [
        _Check(
            "sensor_offline",
            active=unhealthy if fresh else None,
            clear=fresh and not unhealthy,
            at=at,
            title="Energy data is incomplete",
            body="A meter or the data feed is not reporting properly, so some numbers may be missing or estimated.",
            sustain_seconds=SENSOR_OFFLINE_SUSTAIN_SECONDS,
        ),
        _Check(
            "inverter_fault",
            active=bool(o.fault_code) if fresh else None,
            clear=fresh and not o.fault_code,
            at=at,
            title="Inverter or battery fault",
            body=(
                f"The inverter reports fault code {o.fault_code}. Look the code up in the inverter manual or call your "
                "installer; do not open the inverter yourself."
            ),
        ),
    ]
    if o.reading_at is not None:
        age = (now - o.reading_at).total_seconds()
        daylight = sun_elevation_deg(now, p) >= INVERTER_AWAKE_ELEVATION_DEG
        stale_after = _stale_after(o)
        # A connector's normal polling gap is not an offline inverter.
        silent = age > max(INVERTER_OFFLINE_AFTER_SECONDS, stale_after) and daylight
        if not is_connector_source(o.data_source):
            # Simulator (demo) data has no inverter behind it: a gap there means our own pipeline was down, and
            # telling the customer to check their inverter's Wi-Fi would be wrong. Never active; an old latch clears.
            active: bool | None = False
        elif silent and not judge_gaps:
            # The caller cannot vouch that our own side was up for the whole gap (worker just started, or every home
            # went silent at once): "cannot tell now", which neither fires nor clears.
            active = None
        else:
            active = silent
        checks.append(
            _Check(
                "inverter_offline",
                active=active,
                clear=age <= stale_after,
                at=now,
                title="Inverter is not sending data",
                body=(
                    f"No reading from your inverter for {_fmt_duration(age)} in daylight. Check that the inverter is on "
                    "and its Wi-Fi or data logger is connected."
                ),
            )
        )
    return checks


def _solar_check(p: HomeAlertProfile, o: Observation, fresh: bool, at: datetime) -> list[_Check]:
    expected = expected_solar_kw(o.radiation_wm2, p) if fresh else None
    usable = (
        expected is not None
        and o.solar_kw is not None
        and expected >= SOLAR_LOW_MIN_EXPECTED_FRACTION * p.solar_kwp
        and (o.data_quality or "").strip().lower() not in UNHEALTHY_DATA_QUALITY
        and not is_grid_down(o.grid_status)  # an outage stops or throttles PV by design; the outage alert covers it
    )
    ratio = ((o.solar_kw or 0.0) + o.curtailed_kw) / expected if usable and expected else None
    return [
        _Check(
            "solar_generation_low",
            active=None if ratio is None else ratio < SOLAR_LOW_RATIO,
            clear=ratio is not None and ratio >= SOLAR_LOW_CLEAR_RATIO,
            at=at,
            title="Solar output is unusually low",
            body=(
                f"For 30 minutes the panels have made {ratio * 100 if ratio is not None else 0:.0f}% of what this "
                "sunlight should give. Dust, shade or a tripped string breaker are the usual causes."
            ),
            sustain_seconds=SOLAR_LOW_SUSTAIN_SECONDS,
            cooldown_seconds=SOLAR_LOW_COOLDOWN_SECONDS,
        )
    ]


def _integrate_day(p: HomeAlertProfile, o: Observation, state: AlertState, now: datetime) -> list[AlertDraft]:
    """Accumulate the day's expected kWh from each new reading; judge the day once after sunset; post the daily summary."""
    if o.reading_at is None:
        return []
    zone = p.zone
    at = o.reading_at
    day = at.astimezone(zone).date()
    if state.day != day:
        state.day, state.expected_kwh, state.curtailed_kwh = day, 0.0, 0.0
        state.day_unreliable, state.prev_expected_kw, state.prev_curtailed_kw = False, None, 0.0
        state.prev_solar_today_kwh = None
    is_new = state.last_reading_at is None or at > state.last_reading_at
    expected_now = expected_solar_kw(o.radiation_wm2, p)
    grid_down = is_grid_down(o.grid_status)
    if is_new:
        if state.prev_expected_kw is None:
            # The first reading of the day seen here: if the sun was already up and producing, the morning is missing.
            if (expected_now or 0.0) > 0.0 and sun_elevation_deg(at, p) > INVERTER_AWAKE_ELEVATION_DEG:
                state.day_unreliable = True
        elif state.last_reading_at is not None:
            dt = (at - state.last_reading_at).total_seconds()
            # A polled connector reports every 5-15 min; its normal gap must not mark the day unreliable.
            max_gap = stale_threshold_seconds(o.data_source, MAX_INTEGRATION_GAP_SECONDS)
            if dt > max_gap and (state.prev_expected_kw > 0 or (expected_now or 0.0) > 0):
                state.day_unreliable = True
            else:
                hours = max(0.0, dt) / 3600.0
                state.expected_kwh += state.prev_expected_kw * hours
                state.curtailed_kwh += state.prev_curtailed_kw * hours
        if (o.data_quality or "").strip().lower() in UNHEALTHY_DATA_QUALITY:
            state.day_unreliable = True
        if (expected_now is None and sun_elevation_deg(at, p) > 0) or o.solar_today_kwh is None:
            state.day_unreliable = True
        if (
            o.solar_today_kwh is not None
            and state.prev_solar_today_kwh is not None
            and o.solar_today_kwh < state.prev_solar_today_kwh - COUNTER_RESET_TOLERANCE_KWH
        ):
            # The producer restarted and its "today" counter began again at zero: the day's actual kWh is unknown.
            state.day_unreliable = True
        if o.solar_today_kwh is not None:
            state.prev_solar_today_kwh = o.solar_today_kwh
        # An outage stops on-grid PV by design: neither side of the comparison counts that time.
        state.prev_expected_kw = 0.0 if grid_down else (expected_now or 0.0)
        state.prev_curtailed_kw = 0.0 if grid_down else o.curtailed_kw
        state.last_reading_at = at

    drafts: list[AlertDraft] = []
    if (now - at).total_seconds() > _stale_after(o):
        return drafts
    local = at.astimezone(zone)
    after_sunset = local.hour >= 12 and sun_elevation_deg(at, p) < 0
    if after_sunset and state.underperformance_day != day:
        state.underperformance_day = day
        actual = (o.solar_today_kwh or 0.0) + state.curtailed_kwh
        if (
            not state.day_unreliable
            and state.expected_kwh >= UNDERPERFORMANCE_MIN_EXPECTED_KWH
            and actual < UNDERPERFORMANCE_RATIO * state.expected_kwh
        ):
            share = actual / state.expected_kwh * 100
            drafts.append(
                _draft(
                    "underperformance",
                    "Solar made less than expected today",
                    f"Today the panels made {actual:.1f} kWh, {share:.0f}% of the {state.expected_kwh:.1f} kWh this "
                    "weather should give. If it happens again, clean the panels and check for new shade or a tripped "
                    "string.",
                    dedupe="today",
                )
            )
    if local.hour >= DAILY_SUMMARY_HOUR and state.summary_day != day and o.solar_today_kwh is not None:
        state.summary_day = day
        # A placeholder from the reading's counters: `ops/alerting.AlertEvaluator` replaces it with
        # `daily_summary_draft` over the day's stored ticks (or drops it), because the counters reset with the producer.
        used = f", the home used {o.home_today_kwh:.1f} kWh" if o.home_today_kwh is not None else ""
        drafts.append(
            _draft(
                "daily_energy_summary_ready",
                "Today's energy summary",
                f"Solar made {o.solar_today_kwh:.1f} kWh today{used}. The full breakdown is on your dashboard.",
                dedupe="today",
            )
        )
    return drafts


def daily_summary_draft(
    *,
    solar_kwh: float,
    home_kwh: float,
    reading_count: int,
    covered_minutes: int,
    expected_minutes: int,
) -> AlertDraft | None:
    """
    The daily summary from the day's stored ticks, or None when they cover too little of the day to say anything.

    It never claims "0 kWh" for time with no data: a day the ticks cover only partly is called incomplete and its totals
    are "at least" figures.
    """
    if reading_count <= 0 or covered_minutes < SUMMARY_MIN_COVERED_MINUTES:
        return None
    coverage = covered_minutes / expected_minutes if expected_minutes > 0 else 1.0
    if coverage >= SUMMARY_COMPLETE_COVERAGE:
        body = (
            f"Solar made {solar_kwh:.1f} kWh today, the home used {home_kwh:.1f} kWh. "
            "The full breakdown is on your dashboard."
        )
    else:
        body = (
            f"Readings cover only {_fmt_duration(covered_minutes * 60)} of today, so these totals are incomplete: "
            f"solar made at least {solar_kwh:.1f} kWh and the home used at least {home_kwh:.1f} kWh. "
            "The full breakdown is on your dashboard."
        )
    return _draft("daily_energy_summary_ready", "Today's energy summary", body, dedupe="today")


def evaluate_home(
    profile: HomeAlertProfile,
    observation: Observation,
    state: AlertState,
    now: datetime,
    *,
    judge_gaps: bool = True,
) -> tuple[list[AlertDraft], AlertState]:
    """
    One evaluation step: the alerts that start now, and the state to keep. Pure; `state` is not modified.

    `judge_gaps=False` means the caller cannot vouch that its own pipeline was up while the home was silent (the alert
    worker has just started after an outage of our stack, or every home went silent at once): rules about *missing*
    data (inverter_offline) then hold their state instead of firing.
    """
    nxt = state.model_copy(deep=True)
    o = observation
    fresh = o.reading_at is not None and (now - o.reading_at).total_seconds() <= _stale_after(o)
    at = o.reading_at if o.reading_at is not None else now
    drafts: list[AlertDraft] = []

    outage_was_latched = nxt.latched.get("grid_outage")
    checks = [
        *_grid_checks(profile, o, fresh, at),
        *_battery_checks(profile, o, fresh, at),
        *_health_checks(profile, o, fresh, at, now, judge_gaps),
        *_solar_check(profile, o, fresh, at),
    ]
    for check in checks:
        draft = _step(check, nxt, now)
        if draft is not None:
            drafts.append(draft)
    if outage_was_latched is not None and "grid_outage" not in nxt.latched:
        drafts.append(
            _draft(
                "grid_restored",
                "Power is back",
                f"The grid supply returned after about {_fmt_duration((at - outage_was_latched).total_seconds())}.",
            )
        )
    drafts.extend(_integrate_day(profile, o, nxt, now))
    return drafts, nxt


def recommendation_draft(insight: str | None) -> AlertDraft | None:
    """The "energy insight" feed item of a manual check (an update, never an alert)."""
    text = (insight or "").strip()
    return _draft("recommendation_ready", "Energy insight", text[:500], dedupe="today") if text else None


def local_day_start(now: datetime, zone: tzinfo) -> datetime:
    """Midnight of `now`'s local day in `zone`, as an aware datetime (compare with UTC timestamps directly)."""
    local = now.astimezone(zone)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


__all__ = [
    "AlertDraft",
    "AlertState",
    "HomeAlertProfile",
    "Observation",
    "evaluate_home",
    "daily_summary_draft",
    "category_for",
    "priority_for",
    "is_grid_down",
    "local_day_start",
]
