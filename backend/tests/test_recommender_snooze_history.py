"""Recommendations: "Remind me later" (snooze), the history list, and the home traits that gate the engine's rules."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.agents_platform.ambient.recommender.models import ExportSettlement
from app.agents_platform.ambient.recommender.service import RecommendationService
from app.agents_platform.ambient.recommender.signals import home_traits
from app.modules.energy.schemas import SimulatorProfileOut
from tests.test_recommender_api import BASE, home, issue


async def test_snooze_marks_seen_and_hides_the_item_until_the_time_passes(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-snooze@example.com")
    one, two, _ = await issue(db_session, user_id, household_id)

    snoozed = await client.post(f"{BASE}/{one.id}/snooze?hours=2", headers=headers)
    assert snoozed.status_code == 200
    body = snoozed.json()
    assert body["status"] == "seen" and body["seen_at"] is not None
    until = datetime.fromisoformat(body["snooze_until"])
    assert timedelta(hours=1, minutes=59) < until - datetime.now(timezone.utc) <= timedelta(hours=2)

    open_ids = {i["id"] for i in (await client.get(BASE, headers=headers)).json()["items"]}
    assert str(one.id) not in open_ids and str(two.id) in open_ids, "a snoozed item leaves the open list"
    assert [i["id"] for i in (await client.get(f"{BASE}?status=seen", headers=headers)).json()["items"]] == [str(one.id)]

    one.snooze_until = datetime.now(timezone.utc) - timedelta(minutes=1)
    await db_session.flush()
    open_ids = {i["id"] for i in (await client.get(BASE, headers=headers)).json()["items"]}
    assert str(one.id) in open_ids, "it comes back by itself once the snooze is over"


async def test_a_snoozed_item_can_still_be_acted_on_but_a_settled_one_cannot_be_snoozed(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-snooze-409@example.com")
    one, two, _ = await issue(db_session, user_id, household_id)

    assert (await client.post(f"{BASE}/{one.id}/snooze", headers=headers)).status_code == 200
    assert (await client.post(f"{BASE}/{one.id}/acted", headers=headers)).json()["status"] == "acted"
    assert (await client.post(f"{BASE}/{one.id}/snooze", headers=headers)).status_code == 409
    assert (await client.post(f"{BASE}/{two.id}/dismiss", headers=headers)).status_code == 200
    assert (await client.post(f"{BASE}/{two.id}/snooze", headers=headers)).status_code == 409


async def test_snooze_rejects_a_duration_out_of_range_and_foreign_ids(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-snooze-bad@example.com")
    one, *_ = await issue(db_session, user_id, household_id)
    assert (await client.post(f"{BASE}/{one.id}/snooze?hours=0", headers=headers)).status_code == 400
    assert (await client.post(f"{BASE}/{one.id}/snooze?hours=73", headers=headers)).status_code == 400
    assert (await client.post(f"{BASE}/{uuid.uuid4()}/snooze", headers=headers)).status_code == 404

    other_headers, *_ = await home(client, db_session, "rec-snooze-other@example.com")
    assert (await client.post(f"{BASE}/{one.id}/snooze", headers=other_headers)).status_code == 404


async def test_the_service_refuses_a_snooze_longer_than_three_days(db_session):
    service = RecommendationService(db_session)
    with pytest.raises(ValueError):
        await service.snooze(uuid.uuid4(), "home_x", uuid.uuid4(), duration=timedelta(days=4))


async def test_history_lists_acted_and_dismissed_items_even_when_expired_and_counts_acted(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-history@example.com")
    one, two, three = await issue(db_session, user_id, household_id)
    await client.post(f"{BASE}/{one.id}/acted", headers=headers)
    await client.post(f"{BASE}/{two.id}/dismiss", headers=headers)
    await client.post(f"{BASE}/{three.id}/seen", headers=headers)
    for row in (one, two):
        row.valid_until = datetime.now(timezone.utc) - timedelta(hours=1)
    await db_session.flush()

    response = await client.get(f"{BASE}/history", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["household_id"] == household_id and body["days"] == 30
    assert {i["id"]: i["status"] for i in body["items"]} == {str(one.id): "acted", str(two.id): "dismissed"}
    assert all(i["expired"] for i in body["items"]), "expired decisions stay in the history"
    assert body["count"] == 2 and body["acted_count"] == 1
    assert {i["id"] for i in (await client.get(BASE, headers=headers)).json()["items"]} == {str(three.id)}


async def test_history_counts_only_what_was_acted_on_inside_the_window(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-history-window@example.com")
    one, two, _ = await issue(db_session, user_id, household_id)
    await client.post(f"{BASE}/{one.id}/acted", headers=headers)
    await client.post(f"{BASE}/{two.id}/acted", headers=headers)
    old = datetime.now(timezone.utc) - timedelta(days=40)
    two.acted_at = old
    two.created_at = old
    await db_session.flush()

    body = (await client.get(f"{BASE}/history", headers=headers)).json()
    assert body["acted_count"] == 1 and [i["id"] for i in body["items"]] == [str(one.id)]
    assert (await client.get(f"{BASE}/history?days=60", headers=headers)).json()["acted_count"] == 2
    assert (await client.get(f"{BASE}/history?days=0", headers=headers)).status_code == 400


async def test_history_is_scoped_to_the_owner(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-history-owner@example.com")
    one, *_ = await issue(db_session, user_id, household_id)
    await client.post(f"{BASE}/{one.id}/acted", headers=headers)
    other_headers, *_ = await home(client, db_session, "rec-history-stranger@example.com")
    body = (await client.get(f"{BASE}/history", headers=other_headers)).json()
    assert body["count"] == 0 and body["acted_count"] == 0
    assert (await client.get(f"{BASE}/history?household_id={household_id}", headers=other_headers)).status_code == 404


def profile(**kw) -> SimulatorProfileOut:
    base = dict(
        household_id="home_t", system_type="On-grid", panel_type="mono", panel_qty=10, solar_capacity_kwp=5.0,
        inverter_capacity_kw=5.0, battery_present=False, battery_capacity_kwh=0.0, battery_usable_capacity_kwh=0.0,
        battery_minimum_soc_percent=20.0, battery_max_charge_power_kw=0.0, battery_max_discharge_power_kw=0.0,
        grid_available=True, zero_export_mode=False, tariff_type="Flat rate", meter_type="Net metering",
    )
    base.update(kw)
    return SimulatorProfileOut(**base)


def test_home_traits_come_from_the_onboarding_profile():
    plain = home_traits(profile())
    assert not plain.battery_present and not plain.tod_tariff and plain.export is ExportSettlement.NET_METERING
    assert not plain.evening_use_matters and not plain.self_consumption_pays

    assert home_traits(profile(battery_present=True)).evening_use_matters
    assert home_traits(profile(tariff_type="Time-of-use")).tod_tariff
    assert home_traits(profile(meter_type="Gross metering")).export is ExportSettlement.GROSS
    assert home_traits(profile(meter_type="No export")).export is ExportSettlement.NO_EXPORT
    assert home_traits(profile(meter_type=None, zero_export_mode=True)).export is ExportSettlement.NO_EXPORT
    assert home_traits(profile(meter_type=None)).export is ExportSettlement.UNKNOWN
