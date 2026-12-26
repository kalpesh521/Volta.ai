"""
A real inverter may not report battery SoC / SoH / available energy. Those arrive as None ("unknown") and must stay
unknown on every read path: never 0, never a low-battery alert, never a number in Suryaa's text.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from httpx import AsyncClient

from app.agents_platform.automation import Rule, RuleState, evaluate, reading_from_record
from app.modules.assistant.domain.alerts import AlertState, HomeAlertProfile, Observation, evaluate_home
from app.modules.assistant.domain.analytics import calculate_backup_duration
from app.modules.assistant.domain.answers import _live_sentence
from app.modules.assistant.domain.context import AIContext, battery_facts, live_facts, trend_facts
from app.modules.assistant.domain.freshness import FreshnessStatus, assess_freshness, stale_threshold_seconds
from app.modules.assistant.domain.projection import project_facts
from app.modules.assistant.ops.alerting import observation_from_live
from app.modules.energy.schemas import TelemetryRecord
from app.modules.energy.service import to_live
from app.modules.energy.timescale_store import _CREATE_TABLE_SQL, payload_to_record, record_to_params
from app.modules.energy.ws import telemetry_frame
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_energy import INGEST_HEADERS, TZ, _auth_headers, _tick

UNKNOWN_BATTERY = {
    "battery_soc_percent": "missing",
    "battery_soh_percent": "missing",
    "battery_energy_available_kwh": "missing",
    "solar_power_kw": "measured",
    "home_load_power_kw": "derived",
}
NOW = datetime(2026, 12, 4, 17, 30, tzinfo=timezone.utc)  # 23:00 IST, so solar rules stay quiet


def _connector_payload(ts: datetime, **over) -> dict:
    payload = _tick(ts)
    payload.update(
        data_source="solaredge",
        data_quality="partial",
        battery_soc_percent=None,
        battery_soh_percent=None,
        battery_energy_available_kwh=None,
        field_quality=dict(UNKNOWN_BATTERY),
    )
    payload.update(over)
    return payload


def _record(ts: datetime = NOW, **over) -> TelemetryRecord:
    return TelemetryRecord.model_validate(_connector_payload(ts, **over))


# ---- record, storage -------------------------------------------------------------------------------------------------
def test_a_record_without_battery_readings_validates_and_keeps_them_unknown():
    record = _record()
    assert record.battery_soc_percent is None
    assert record.battery_soh_percent is None
    assert record.battery_energy_available_kwh is None
    assert record.field_quality["battery_soc_percent"] == "missing"


def test_timescale_params_and_payload_round_trip_keep_none():
    record = _record()
    params = record_to_params(record)
    assert params["battery_soc_percent"] is None
    back = payload_to_record(params["payload"])
    assert back.battery_soc_percent is None and back.battery_soh_percent is None
    assert back.field_quality == record.field_quality
    assert json.loads(params["payload"])["battery_soc_percent"] is None


def test_new_timescale_tables_allow_a_null_soc():
    line = next(ln for ln in _CREATE_TABLE_SQL.splitlines() if "battery_soc_percent" in ln)
    assert "NOT NULL" not in line


# ---- live read model ---------------------------------------------------------------------------------------------------
def test_live_snapshot_shows_none_and_says_not_reported():
    live = to_live(_record())
    assert live.battery.soc_percent is None
    assert live.battery.soh_percent is None
    assert live.battery.energy_available_kwh is None
    assert live.field_quality == UNKNOWN_BATTERY
    assert "battery level not reported" in live.text
    assert "0%" not in live.text


def test_simulator_snapshot_is_unchanged():
    live = to_live(TelemetryRecord.model_validate(_tick(NOW)))
    assert live.battery.soc_percent == 62.0
    assert live.field_quality == {}
    assert "battery 62%" in live.text


async def test_live_api_returns_null_battery_and_field_quality(client: AsyncClient):
    headers = await _auth_headers(client, "nullsoc@example.com")
    household_id = await complete_hybrid_onboarding(client, headers)
    ts = datetime(2026, 8, 29, 12, 30, tzinfo=TZ)
    ingested = await client.post(
        "/energy/ingest", json=_connector_payload(ts, household_id=household_id), headers=INGEST_HEADERS
    )
    assert ingested.status_code == 202, ingested.text

    body = (await client.get(f"/energy/{household_id}/live", headers=headers)).json()
    assert body["battery"]["soc_percent"] is None
    assert body["battery"]["soh_percent"] is None
    assert body["battery"]["energy_available_kwh"] is None
    assert body["field_quality"]["battery_soc_percent"] == "missing"
    assert body["data_source"] == "solaredge"
    assert "not reported" in body["text"]

    battery = (await client.get(f"/energy/{household_id}/battery", headers=headers)).json()
    assert battery["soc_percent"] is None


# ---- freshness ---------------------------------------------------------------------------------------------------------
def test_stale_threshold_depends_on_the_source():
    assert stale_threshold_seconds("simulator", 600) == 600
    assert stale_threshold_seconds(None, 600) == 600
    assert stale_threshold_seconds("solaredge", 600, connector_stale_after_seconds=1800) == 3600
    assert stale_threshold_seconds("fronius", 7200, connector_stale_after_seconds=1800) == 7200  # never tighter


def test_a_twenty_minute_old_connector_reading_is_fresh_but_a_simulator_one_is_stale():
    data_time = NOW - timedelta(minutes=20)
    connector = assess_freshness(data_time, now=NOW, threshold_seconds=600, data_source="solaredge")
    simulator = assess_freshness(data_time, now=NOW, threshold_seconds=600, data_source="simulator")
    assert connector.status is FreshnessStatus.FRESH and connector.threshold_seconds == 3600
    assert simulator.status is FreshnessStatus.STALE
    old = assess_freshness(NOW - timedelta(hours=2), now=NOW, threshold_seconds=600, data_source="solaredge")
    assert old.status is FreshnessStatus.STALE


def test_ws_snapshot_staleness_follows_the_source():
    ten_min_old = NOW - timedelta(minutes=10)
    assert telemetry_frame(_record(ten_min_old), snapshot=True, now=NOW)["stale"] is False
    simulator = TelemetryRecord.model_validate(_tick(ten_min_old))
    assert telemetry_frame(simulator, snapshot=True, now=NOW)["stale"] is True


# ---- alerts and automation -----------------------------------------------------------------------------------------
HYBRID = HomeAlertProfile(
    battery_present=True, reserve_percent=20.0, grid_connected=True, solar_kwp=4.0, inverter_kw=5.0,
    sanctioned_load_kw=5.0, latitude=18.52, longitude=73.86,
)


def test_low_battery_alerts_do_not_fire_on_unknown_soc_in_a_power_cut():
    state = AlertState()
    fired: list[str] = []
    for i in range(6):
        at = NOW + timedelta(minutes=i)
        o = Observation(reading_at=at, data_source="solaredge", data_quality="partial", grid_status="outage",
                        soc_percent=None, import_kw=0.0)
        drafts, state = evaluate_home(HYBRID, o, state, at)
        fired += [d.kind for d in drafts]
    assert "low_battery" not in fired and "battery_below_reserve" not in fired
    assert "grid_outage" in fired  # the rest of the rules still work on a connector home


def test_observation_from_live_carries_source_and_unknown_soc():
    o = observation_from_live(to_live(_record()))
    assert o.soc_percent is None and o.data_source == "solaredge"


def test_a_connector_polling_gap_is_not_stale_and_not_an_offline_inverter():
    noon = datetime(2026, 12, 4, 6, 30, tzinfo=timezone.utc)
    reading = noon - timedelta(minutes=20)
    o = Observation(reading_at=reading, data_source="solaredge", data_quality="partial", grid_status="outage",
                    soc_percent=50.0)
    drafts, _ = evaluate_home(HYBRID, o, AlertState(), noon)
    kinds = [d.kind for d in drafts]
    assert "inverter_offline" not in kinds
    assert "grid_outage" in kinds  # 20 min old still counts as "now" for a polled connector
    # A simulator reading that old is stale (no grid_outage from it) and, having no inverter behind it, never offline.
    sim = Observation(reading_at=reading, data_source="simulator", data_quality="good", grid_status="outage")
    sim_drafts, _ = evaluate_home(HYBRID, sim, AlertState(), noon)
    assert [d.kind for d in sim_drafts] == []


def test_low_soc_automation_rule_does_not_fire_on_unknown_soc():
    rule = Rule.model_validate({
        "id": "r1", "name": "Low battery", "cooldown_seconds": 60,
        "trigger": {"kind": "compare", "metric": "battery.soc_percent", "op": "<", "value": 20},
        "actions": [{"kind": "notify", "channel": "app", "template": "rule_triggered", "params": {}}],
    })
    state = RuleState()
    for i in range(5):
        at = NOW + timedelta(minutes=i)
        reading = reading_from_record(_record(at))
        assert reading.soc_percent is None
        state, firings = evaluate(rule, state, reading, at)
        assert firings == []
    low = reading_from_record(_record(NOW + timedelta(minutes=6), battery_soc_percent=10.0))
    _, firings = evaluate(rule, state, low, NOW + timedelta(minutes=6))
    assert firings  # the same rule fires once a real SoC arrives


# ---- assistant context ---------------------------------------------------------------------------------------------
def _context(record: TelemetryRecord) -> AIContext:
    live = to_live(record)
    return AIContext(
        live_energy=live_facts(live),
        battery=battery_facts(live.battery, live.timestamp),
        recent_trend=trend_facts([_record(record.timestamp - timedelta(minutes=10), battery_soc_percent=40.0), record]),
    )


def test_assistant_context_carries_provenance_and_never_a_zero_soc():
    ctx = _context(_record())
    payload = ctx.prompt_payload()
    assert payload["live_energy"]["data_source"] == "solaredge"
    assert payload["live_energy"]["field_quality"] == {
        "battery_soc_percent": "missing",
        "battery_soh_percent": "missing",
        "battery_energy_available_kwh": "missing",
        "home_load_power_kw": "derived",
    }
    battery = payload["battery"]
    assert "soc_percent" not in battery and "soh_percent" not in battery and "energy_available_kwh" not in battery
    assert battery["not_reported"] == ["soc_percent", "soh_percent", "energy_available_kwh"]
    assert "battery_soc_change_percent" not in payload["recent_trend"]
    projected = project_facts(payload, set())
    assert projected["live_energy"]["data_source"] == "solaredge"
    assert projected["battery"]["not_reported"]
    sentence = _live_sentence(ctx) or ""
    assert "not reported" in sentence and "0%" not in sentence


def test_simulator_context_has_no_provenance_fields():
    record = TelemetryRecord.model_validate(_tick(NOW))
    live = to_live(record)
    payload = AIContext(live_energy=live_facts(live), battery=battery_facts(live.battery, live.timestamp)).prompt_payload()
    assert "field_quality" not in payload["live_energy"]
    assert "not_reported" not in payload["battery"]
    assert "data_source" not in project_facts(payload, set())["live_energy"]


def test_backup_duration_is_not_estimated_without_soc():
    ctx = _context(_record())
    backup = calculate_backup_duration(ctx.battery, None, 1.5)
    assert backup.battery_present is True
    assert backup.backup_hours is None and backup.usable_energy_kwh is None
    assert "does not report" in backup.note
