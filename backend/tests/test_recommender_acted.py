"""
How a recommendation becomes `acted` (tracker 4.4b): the matching rules, scoping, idempotence, the explicit endpoint, and
the two real hooks (a confirmed device action, an approved automation rule). In-memory SQLite, no model.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from app.agents_platform.ambient.acted import ActedOrigin, ActedSignal
from app.agents_platform.ambient.recommender.acting import HEAVY_LOADS, device_slug, facts_of, matches
from app.agents_platform.ambient.recommender.engine import recommend
from app.agents_platform.ambient.recommender.models import Kind
from app.agents_platform.ambient.recommender.service import RecommendationService, RecommendationStateError
from app.agents_platform.ambient.recommender.tables import RecommendationRow
from app.agents_platform.agents.device_action.deps import get_command_publisher
from app.agents_platform.agents.device_action.publisher import RecordingPublisher
from app.agents_platform.automation.context import device_names, device_types
from app.agents_platform.automation.service import AutomationService
from app.core.config import settings
from main import app
from tests.assistant_helpers import TZ, ingest, make_tick
from tests.test_automation_service import CONTEXT, PROFILE, T0, heater_when_surplus, make_user
from tests.test_automation_service import HOME as RULE_HOME
from tests.test_automation_service import OTHER_HOME as RULE_OTHER_HOME
from tests.test_recommender_engine import appliance, forecast_facts, inputs, optimizer_facts
from tests.test_recommender_service import CLOCK_NOW, HOME, OTHER_HOME, store, svc, target
from tests.test_safe_actions import HEATER

BASE = "/v2/assistant/recommendations"


def signal(user, device="washing_machine", command="on", *, home=HOME, at=CLOCK_NOW, origin=ActedOrigin.DEVICE_CONFIRMED):
    return ActedSignal(user.id, home, device, command, at, origin)


def items_of(kind: Kind, **kw):
    return [r for r in recommend(inputs(max_items=3, **kw)).items if r.candidate.kind is kind]


CLOUDY = [r for r in recommend(inputs(forecast=forecast_facts(solar_kwh_next_24h=5.0))).items if r.candidate.kind is Kind.CLOUDY_DAY]


async def statuses(db) -> dict[str, str]:
    rows = (await db.execute(select(RecommendationRow))).scalars().all()
    return {f"{r.kind}:{r.household_id}:{r.user_id}": r.status for r in rows}


# ----------------------------------------------------------------------------------------------- the matching rules


@pytest.mark.parametrize(
    ("kind", "facts", "device", "command", "expected"),
    [
        ("shift_appliance", {"appliance": {"name": "washing machine"}}, "washing_machine", "on", True),
        ("shift_appliance", {"appliance": {"name": "Washing machine"}}, "washing_machine", "schedule", True),
        ("shift_appliance", {"appliance": {"name": "EV charger"}}, "ev_charger", "set_level", True),
        ("shift_appliance", {"appliance": {"name": "washing machine"}}, "water_heater", "on", False),  # another device
        ("shift_appliance", {"appliance": {"name": "washing machine"}}, "washing_machine", "off", False),  # not starting it
        ("shift_appliance", {"appliance": {"name": "washing machine"}}, "washing_machine", "turn_off", False),
        ("shift_appliance", {"appliance": {"name": "washing machine"}}, "washing_machine", "turn_on", True),  # the DSL's word
        ("shift_appliance", {}, "washing_machine", "on", False),  # facts without a target match nothing
        ("shift_appliance", {"appliance": "washing machine"}, "washing_machine", "on", False),
        ("use_surplus", {}, "washing_machine", "on", True),
        ("use_surplus", {}, "water_heater", "schedule", True),
        ("use_surplus", {}, "air_conditioner", "on", False),  # not a deferrable load
        ("use_surplus", {}, "refrigerator", "on", False),
        ("use_surplus", {}, "washing_machine", "off", False),
        ("evening_shortfall", {}, "washing_machine", "on", False),  # names no device: only the user can say so
        ("battery_evening_peak", {}, "washing_machine", "on", False),
        ("cloudy_day", {}, "washing_machine", "on", False),
        ("raise_self_consumption", {}, "washing_machine", "on", False),
    ],
)
def test_what_counts_as_following_the_advice(kind, facts, device, command, expected):
    user = type("U", (), {"id": uuid.uuid4()})()
    assert matches(kind, facts, signal(user, device, command)) is expected


def test_every_kind_is_decided_on_purpose():
    """Adding a kind must be a decision here, not a silent default: only these two are ever matched automatically."""
    user = type("U", (), {"id": uuid.uuid4()})()
    auto = {
        kind.value
        for kind in Kind
        if any(matches(kind.value, {"appliance": {"name": d}}, signal(user, d, "on")) for d in HEAVY_LOADS | {"air_conditioner"})
    }
    assert auto == {"shift_appliance", "use_surplus"}


def test_device_slugs_and_unreadable_facts():
    assert device_slug("Washing  Machine") == "washing_machine" and device_slug("EV-charger") == "ev_charger"
    assert facts_of("not json") == {} and facts_of("[1]") == {} and facts_of(None) == {}
    assert facts_of('{"a": 1}') == {"a": 1}


# --------------------------------------------------------------------------------------------- the service


async def test_a_matching_action_marks_exactly_the_advice_it_fulfils(db_session):
    user = await make_user(db_session)
    rows = await store(db_session, user, items=items_of(Kind.SHIFT_APPLIANCE) + items_of(Kind.USE_SURPLUS) + CLOUDY)
    by_kind = {}
    for r in rows:
        by_kind.setdefault(r.kind, []).append(r)

    changed = await svc(db_session).record_signal(signal(user, "washing_machine", "on"))

    acted = {r.id for r in rows if r.status == "acted"}
    shift_washer = [r for r in by_kind["shift_appliance"] if '"washing machine"' in r.facts_json]
    shift_other = [r for r in by_kind["shift_appliance"] if '"washing machine"' not in r.facts_json]
    assert shift_washer and shift_other, "the fixture has advice for two appliances"
    assert {r.id for r in shift_washer + by_kind["use_surplus"]} == acted and changed == len(acted)
    assert all(r.status == "new" for r in shift_other + by_kind["cloudy_day"])
    assert all(r.acted_at is not None for r in rows if r.status == "acted")


async def test_the_hook_is_idempotent(db_session):
    user = await make_user(db_session)
    await store(db_session, user, items=items_of(Kind.USE_SURPLUS))

    first = await svc(db_session).record_signal(signal(user))
    stamp = (await db_session.execute(select(RecommendationRow.acted_at))).scalar_one()
    later = await svc(db_session, CLOCK_NOW + timedelta(hours=1)).record_signal(signal(user))

    assert (first, later) == (1, 0)
    assert (await db_session.execute(select(RecommendationRow.acted_at))).scalar_one() == stamp, "a repeat does not move the timestamp"


async def test_seen_advice_can_be_acted_on_but_dismissed_advice_cannot(db_session):
    user = await make_user(db_session)
    rows = await store(db_session, user, items=items_of(Kind.USE_SURPLUS) + items_of(Kind.SHIFT_APPLIANCE)[:1])
    surplus, shift = sorted(rows, key=lambda r: r.kind)[1], sorted(rows, key=lambda r: r.kind)[0]
    surplus.status, shift.status = "seen", "dismissed"
    await db_session.flush()

    await svc(db_session).record_signal(signal(user, "washing_machine"))

    assert (surplus.status, shift.status) == ("acted", "dismissed")


@pytest.mark.parametrize("offset_hours", [-1, 24, 48])
async def test_an_action_outside_the_validity_window_does_not_count(db_session, offset_hours):
    user = await make_user(db_session)
    await store(db_session, user, items=items_of(Kind.USE_SURPLUS))
    row = (await db_session.execute(select(RecommendationRow))).scalar_one()
    row.valid_from, row.valid_until = CLOCK_NOW, CLOCK_NOW + timedelta(hours=24)  # [from, until)
    await db_session.flush()

    changed = await svc(db_session).record_signal(signal(user, at=CLOCK_NOW + timedelta(hours=offset_hours)))

    assert changed == 0 and row.status == "new"


async def test_the_window_includes_its_start_and_excludes_its_end(db_session):
    user = await make_user(db_session)
    await store(db_session, user, items=items_of(Kind.USE_SURPLUS))
    row = (await db_session.execute(select(RecommendationRow))).scalar_one()
    row.valid_from, row.valid_until = CLOCK_NOW, CLOCK_NOW + timedelta(hours=24)
    await db_session.flush()

    assert await svc(db_session).record_signal(signal(user, at=CLOCK_NOW + timedelta(hours=24))) == 0
    assert await svc(db_session).record_signal(signal(user, at=CLOCK_NOW)) == 1


async def test_another_users_or_another_homes_advice_is_never_touched(db_session):
    me, other = await make_user(db_session), await make_user(db_session)
    mine = await store(db_session, me, items=items_of(Kind.USE_SURPLUS))
    theirs = await store(db_session, other, home=OTHER_HOME, items=items_of(Kind.USE_SURPLUS))  # same advice, another user and home
    elsewhere = await store(db_session, me, home="home_zzz", items=items_of(Kind.USE_SURPLUS))  # my other home
    # Even a row that names *my* home id but belongs to another user (it cannot exist in production, where a home id
    # has one owner, but the query must not depend on that).
    stray = await store(db_session, other, home=HOME, run_key="2026-11-15", items=items_of(Kind.USE_SURPLUS))

    changed = await svc(db_session).record_signal(signal(me))

    assert changed == 1
    assert (mine[0].status, theirs[0].status, elsewhere[0].status, stray[0].status) == ("acted", "new", "new", "new")


async def test_a_signal_with_no_matching_advice_changes_nothing(db_session):
    user = await make_user(db_session)
    assert await svc(db_session).record_signal(signal(user)) == 0
    await store(db_session, user, items=CLOUDY)
    assert await svc(db_session).record_signal(signal(user)) == 0


async def test_a_failing_hook_never_fails_the_caller_and_leaves_no_half_write(db_session, monkeypatch):
    user = await make_user(db_session)
    rows = await store(db_session, user, items=items_of(Kind.USE_SURPLUS))
    service = svc(db_session)

    async def boom(self_, rec_row_flush=None):
        raise RuntimeError("storage down")

    monkeypatch.setattr(type(service._repo), "flush", boom)
    assert await service.on_user_acted(signal(user)) == 0  # logged, not raised
    monkeypatch.undo()

    await db_session.refresh(rows[0])
    assert rows[0].status == "new", "the bookkeeping that failed was rolled back with its savepoint"


async def test_the_explicit_call_is_idempotent_and_refuses_what_was_dismissed(db_session):
    user = await make_user(db_session)
    rows = await store(db_session, user, items=CLOUDY + items_of(Kind.USE_SURPLUS))
    a, b = rows[0], rows[1]

    first = await svc(db_session).mark_acted(user.id, HOME, a.id)
    stamp = first.acted_at
    again = await svc(db_session, CLOCK_NOW + timedelta(hours=2)).mark_acted(user.id, HOME, a.id)
    assert again.status == "acted" and again.acted_at == stamp

    await svc(db_session).dismiss(user.id, HOME, b.id)
    with pytest.raises(RecommendationStateError):
        await svc(db_session).mark_acted(user.id, HOME, b.id)
    assert b.status == "dismissed"


# ----------------------------------------------------------------------------------------- the explicit endpoint


async def home(client, db_session, email: str):
    from tests.test_recommender_api import home as make_home

    return await make_home(client, db_session, email)


async def test_the_user_can_say_they_acted_and_only_for_their_own_advice(client, db_session):
    from tests.test_recommender_api import issue

    headers, household_id, user_id = await home(client, db_session, "acted-api@example.com")
    other_headers, _, _ = await home(client, db_session, "acted-api-other@example.com")
    rows = await issue(db_session, user_id, household_id)

    assert (await client.post(f"{BASE}/{rows[0].id}/acted")).status_code == 401
    assert (await client.post(f"{BASE}/{rows[0].id}/acted", headers=other_headers)).status_code == 404, "another user's id is a 404"
    assert (await client.post(f"{BASE}/{uuid.uuid4()}/acted", headers=headers)).status_code == 404

    done = await client.post(f"{BASE}/{rows[0].id}/acted", headers=headers)
    again = await client.post(f"{BASE}/{rows[0].id}/acted", headers=headers)
    assert done.status_code == again.status_code == 200
    assert done.json()["status"] == "acted" and done.json()["acted_at"] == again.json()["acted_at"]
    assert (await client.get(f"{BASE}?status=acted", headers=headers)).json()["count"] == 1
    assert (await client.get(f"{BASE}", headers=headers)).json()["count"] == 2, "acted items leave the default list"

    await client.post(f"{BASE}/{rows[1].id}/dismiss", headers=headers)
    refused = await client.post(f"{BASE}/{rows[1].id}/acted", headers=headers)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "recommendation_state"


# -------------------------------------------------------------------------- the real hooks: device and rule


@pytest.fixture
def publisher(monkeypatch):
    recorder = RecordingPublisher()
    app.dependency_overrides[get_command_publisher] = lambda: recorder
    monkeypatch.setattr(settings, "DEVICE_CONTROL_ENABLED", True)
    monkeypatch.setattr(settings, "DEVICE_KILL_SWITCH", False)
    yield recorder
    app.dependency_overrides.pop(get_command_publisher, None)


async def issue_washing_advice(db_session, user_id, household_id):
    now = datetime.now(timezone.utc)
    items = [r for r in recommend(inputs(now=now, optimizer=optimizer_facts(appliances=[appliance("water heater", 4.1, "12:00", "06:00")])) ).items
             if r.candidate.kind is Kind.SHIFT_APPLIANCE]
    assert len(items) == 1
    await RecommendationService(db_session, clock=lambda: now).record_run(
        type("T", (), {"user_id": user_id, "household_id": household_id, "tier": None})(), now.date().isoformat(), items, {}, outcome="generated"
    )
    return (await db_session.execute(select(RecommendationRow).where(RecommendationRow.household_id == household_id))).scalar_one()


async def test_confirming_the_advised_device_action_marks_the_advice_acted_only_after_the_user_confirms(client, db_session, publisher):
    headers, household_id, user_id = await home(client, db_session, "acted-device@example.com")
    other_headers, other_home, other_id = await home(client, db_session, "acted-device-other@example.com")
    mine = await issue_washing_advice(db_session, user_id, household_id)
    theirs = await issue_washing_advice(db_session, other_id, other_home)
    now = datetime.now(TZ).replace(microsecond=0)
    await ingest(client, make_tick(now, household_id=household_id, soc=70, solar_kw=3.2, load_kw=0.8, devices=[HEATER]))

    proposed = (await client.post("/assistant/actions/propose", json={"question": "Run the water heater now."}, headers=headers)).json()
    assert proposed["status"] == "awaiting_confirmation"
    await db_session.refresh(mine)
    assert mine.status == "new", "a proposal is not an action: nothing happens until the user confirms"

    declined = await client.post(f"/assistant/actions/{proposed['proposal_id']}/confirm", json={"confirmed": False}, headers=headers)
    assert declined.status_code == 200
    await db_session.refresh(mine)
    assert mine.status == "new", "declining does not count"

    again = (await client.post("/assistant/actions/propose", json={"question": "Run the water heater now."}, headers=headers)).json()
    confirmed = await client.post(f"/assistant/actions/{again['proposal_id']}/confirm", json={"confirmed": True}, headers=headers)
    assert confirmed.json()["status"] == "queued"

    await db_session.refresh(mine)
    await db_session.refresh(theirs)
    assert (mine.status, theirs.status) == ("acted", "new"), "the confirming user's advice, and nobody else's"
    assert mine.acted_at is not None


async def test_a_confirmation_for_a_device_the_advice_is_not_about_leaves_it_alone(client, db_session, publisher):
    headers, household_id, user_id = await home(client, db_session, "acted-nomatch@example.com")
    advice = await issue_washing_advice(db_session, user_id, household_id)
    advice.facts_json = advice.facts_json.replace("water heater", "washing machine")  # the advice is about the washer
    await db_session.flush()
    now = datetime.now(TZ).replace(microsecond=0)
    await ingest(client, make_tick(now, household_id=household_id, soc=70, solar_kw=3.2, load_kw=0.8, devices=[HEATER]))
    proposed = (await client.post("/assistant/actions/propose", json={"question": "Run the water heater now."}, headers=headers)).json()

    await client.post(f"/assistant/actions/{proposed['proposal_id']}/confirm", json={"confirmed": True}, headers=headers)

    await db_session.refresh(advice)
    assert advice.status == "new"


async def rule_service(db, *, hook=True):
    return AutomationService(
        db, max_rules=10, max_pending=5, clock=lambda: T0,
        on_acted=RecommendationService(db, clock=lambda: T0).on_user_acted if hook else None,
    )


async def propose_heater_rule(db, user, home=RULE_HOME):
    # The same service the API builds, hook included: proposing must still not count as acting.
    return await (await rule_service(db)).propose(
        user_id=user.id, household_id=home, raw=heater_when_surplus(), context=CONTEXT, device_names=device_names(PROFILE)
    )


async def seed_water_heater_advice(db, user, home=RULE_HOME):
    items = [r for r in recommend(inputs(optimizer=optimizer_facts(appliances=[appliance("water heater", 4.1, "12:00", "06:00")])) ).items
             if r.candidate.kind is Kind.SHIFT_APPLIANCE]
    await RecommendationService(db, clock=lambda: T0).record_run(target(user, home), "2026-11-14", items, {}, outcome="generated")
    row = (await db.execute(select(RecommendationRow).where(RecommendationRow.household_id == home, RecommendationRow.user_id == user.id))).scalar_one()
    row.valid_from, row.valid_until = T0 - timedelta(hours=1), T0 + timedelta(hours=23)
    await db.flush()
    return row


async def test_approving_a_rule_that_proposes_the_advised_device_marks_the_advice_acted(db_session):
    user, other = await make_user(db_session), await make_user(db_session)
    advice = await seed_water_heater_advice(db_session, user)
    others = await seed_water_heater_advice(db_session, other, RULE_OTHER_HOME)
    out = await propose_heater_rule(db_session, user)
    await db_session.refresh(advice)
    assert advice.status == "new", "proposing a rule is not acting"

    await (await rule_service(db_session)).approve(
        user_id=user.id, household_id=RULE_HOME, automation_id=out.id, fingerprint=out.fingerprint, device_types=device_types(PROFILE)
    )

    await db_session.refresh(advice)
    await db_session.refresh(others)
    assert (advice.status, others.status) == ("acted", "new")


async def test_a_refused_approval_marks_nothing(db_session):
    user = await make_user(db_session)
    advice = await seed_water_heater_advice(db_session, user)
    out = await propose_heater_rule(db_session, user)

    with pytest.raises(Exception):
        await (await rule_service(db_session)).approve(user_id=user.id, household_id=RULE_HOME, automation_id=out.id, fingerprint="f" * 64)

    await db_session.refresh(advice)
    assert advice.status == "new"


async def test_a_rule_that_only_notifies_marks_nothing(db_session):
    from tests.test_automation_service import low_battery

    user = await make_user(db_session)
    advice = await seed_water_heater_advice(db_session, user)
    out = await (await rule_service(db_session, hook=False)).propose(
        user_id=user.id, household_id=RULE_HOME, raw=low_battery(), context=CONTEXT, device_names=device_names(PROFILE)
    )

    await (await rule_service(db_session)).approve(user_id=user.id, household_id=RULE_HOME, automation_id=out.id, fingerprint=out.fingerprint)

    await db_session.refresh(advice)
    assert advice.status == "new"


async def test_without_the_profile_a_rule_device_id_is_read_without_its_dev_prefix(db_session):
    user = await make_user(db_session)
    advice = await seed_water_heater_advice(db_session, user)
    out = await propose_heater_rule(db_session, user)

    await (await rule_service(db_session)).approve(user_id=user.id, household_id=RULE_HOME, automation_id=out.id, fingerprint=out.fingerprint)

    await db_session.refresh(advice)
    assert advice.status == "acted"


# --------------------------------------------------------------------------------------- never a model


def test_nothing_in_the_agents_or_the_supervisor_can_set_acted():
    root = Path(__file__).resolve().parents[1] / "app" / "agents_platform"
    offenders = []
    for folder in ("agents", "orchestration", "guardrails", "memory_store"):
        for path in (root / folder).rglob("*.py"):
            text = path.read_text()
            if any(word in text for word in ("mark_acted", "record_signal", "on_user_acted", "Status.ACTED", "ActedSignal")):
                if "device_action" not in path.parts:  # the confirm path is the one allowed emitter
                    offenders.append(str(path.relative_to(root)))
    assert offenders == []
