"""Recommendations over HTTP: auth, ownership (404 never 403), validation (400), the status actions, the plan-tier read rule."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.agents_platform.ambient.common import HouseholdTarget
from app.agents_platform.ambient.recommender.engine import recommend
from app.agents_platform.ambient.recommender.models import OPTIMIZER_KINDS
from app.agents_platform.ambient.recommender.service import RecommendationService
from app.agents_platform.ambient.recommender.tables import RecommendationRow
from app.agents_platform.budgets.tiers import Tier
from app.ai.config import ai_settings
from app.models.user import User
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_recommender_engine import inputs

BASE = "/v2/assistant/recommendations"
OPTIMIZER_VALUES = {k.value for k in OPTIMIZER_KINDS}


async def home(client, db_session, email: str, *, tier: str = "plus") -> tuple[dict[str, str], str, uuid.UUID]:
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(client, headers)
    user = (await db_session.execute(select(User).where(User.email == email))).scalar_one()
    user.plan_tier = tier
    await db_session.flush()
    return headers, household_id, user.id


async def issue(db_session, user_id, household_id):
    """Store a run of recommendations that are valid for a day from the real clock, as the worker would."""
    now = datetime.now(timezone.utc)
    items = list(recommend(inputs(now=now)).items)
    await RecommendationService(db_session, clock=lambda: now).record_run(
        HouseholdTarget(user_id, household_id, Tier.PLUS), now.date().isoformat(), items, {}, outcome="generated"
    )
    rows = (await db_session.execute(select(RecommendationRow).where(RecommendationRow.household_id == household_id))).scalars().all()
    return sorted(rows, key=lambda r: r.rank)


async def test_it_needs_a_login(client):
    assert (await client.get(BASE)).status_code == 401
    assert (await client.post(f"{BASE}/{uuid.uuid4()}/seen")).status_code == 401
    assert (await client.post(f"{BASE}/{uuid.uuid4()}/dismiss")).status_code == 401


async def test_a_user_who_has_not_finished_onboarding_gets_403_like_the_other_home_apis(client):
    headers = await auth_headers(client, "rec-noboard@example.com")
    assert (await client.get(BASE, headers=headers)).status_code == 403


async def test_the_list_shows_the_homes_recommendations_ranked_with_their_impact_and_flags(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-list@example.com")
    await issue(db_session, user_id, household_id)

    response = await client.get(BASE, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["household_id"] == household_id and body["count"] == len(body["items"]) == 3
    assert [i["rank"] for i in body["items"]] == [1, 2, 3]
    first = body["items"][0]
    assert first["status"] == "new" and first["expired"] is False and first["narration"] == "deterministic"
    assert first["unverified"] is True and first["impact"]["unverified"] is True and first["impact"]["savings_inr"] > 0
    assert first["body"] and first["title"] and first["valid_until"] > first["valid_from"]
    assert (await client.get(f"{BASE}?limit=1", headers=headers)).json()["count"] == 1


async def test_seen_and_dismiss_change_the_status_and_are_safe_to_repeat(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-actions@example.com")
    rows = await issue(db_session, user_id, household_id)
    one, two = rows[0], rows[1]

    seen = await client.post(f"{BASE}/{one.id}/seen", headers=headers)
    again = await client.post(f"{BASE}/{one.id}/seen", headers=headers)
    assert seen.status_code == again.status_code == 200
    assert seen.json()["status"] == "seen" and seen.json()["seen_at"] == again.json()["seen_at"]

    dismissed = await client.post(f"{BASE}/{two.id}/dismiss", headers=headers)
    assert dismissed.status_code == 200 and dismissed.json()["status"] == "dismissed"
    assert (await client.post(f"{BASE}/{two.id}/dismiss", headers=headers)).json()["status"] == "dismissed"

    shown = {i["id"] for i in (await client.get(BASE, headers=headers)).json()["items"]}
    assert str(two.id) not in shown and str(one.id) in shown, "seen stays listed, dismissed is hidden"
    only_dismissed = (await client.get(f"{BASE}?status=dismissed", headers=headers)).json()["items"]
    assert [i["id"] for i in only_dismissed] == [str(two.id)]
    assert (await client.get(f"{BASE}/{two.id}", headers=headers)).json()["status"] == "dismissed"


async def test_dismissing_something_already_acted_on_is_a_409(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-acted@example.com")
    (row, *_) = await issue(db_session, user_id, household_id)
    await RecommendationService(db_session).mark_acted(user_id, household_id, row.id)

    response = await client.post(f"{BASE}/{row.id}/dismiss", headers=headers)

    assert response.status_code == 409 and response.json()["error"]["code"] == "recommendation_state"


async def test_another_users_recommendation_is_a_404_for_every_action_and_never_a_403(client, db_session):
    _, household_id, owner_id = await home(client, db_session, "rec-owner@example.com")
    stranger_headers, _, _ = await home(client, db_session, "rec-stranger@example.com")
    (row, *_) = await issue(db_session, owner_id, household_id)

    for method, path in (("get", ""), ("post", "/seen"), ("post", "/dismiss")):
        response = await getattr(client, method)(f"{BASE}/{row.id}{path}", headers=stranger_headers)
        assert response.status_code == 404 and response.json()["error"]["code"] == "recommendation_not_found"
    assert (await client.get(BASE, headers=stranger_headers)).json()["count"] == 0
    assert (await client.get(f"{BASE}?household_id={household_id}", headers=stranger_headers)).status_code == 404, "another user's home is unknown to you"


async def test_an_unknown_id_and_an_unknown_home_are_404(client, db_session):
    headers, _, _ = await home(client, db_session, "rec-unknown@example.com")
    assert (await client.get(f"{BASE}/{uuid.uuid4()}", headers=headers)).status_code == 404
    assert (await client.get(f"{BASE}?household_id=home_doesnotexist", headers=headers)).status_code == 404


async def test_malformed_input_is_a_400_with_the_standard_error_shape(client, db_session):
    headers, _, _ = await home(client, db_session, "rec-validation@example.com")
    for url in (f"{BASE}/not-a-uuid", f"{BASE}?status=bogus", f"{BASE}?limit=0", f"{BASE}?limit=500", f"{BASE}?include_expired=maybe"):
        response = await client.get(url, headers=headers)
        assert response.status_code == 400 and response.json()["error"]["code"] == "validation_error", url
    assert (await client.post(f"{BASE}/not-a-uuid/seen", headers=headers)).status_code == 400
    assert (await client.post(f"{BASE}/not-a-uuid/dismiss", headers=headers)).status_code == 400


async def test_a_free_user_never_sees_optimizer_backed_items_even_ones_made_while_on_plus(client, db_session, monkeypatch):
    monkeypatch.setattr(ai_settings, "PLAN_TIERS_ENABLED", True)
    headers, household_id, user_id = await home(client, db_session, "rec-downgrade@example.com", tier="plus")
    rows = await issue(db_session, user_id, household_id)
    optimizer_row = next(r for r in rows if r.kind in OPTIMIZER_VALUES)
    plus_view = {i["kind"] for i in (await client.get(BASE, headers=headers)).json()["items"]}
    assert plus_view & OPTIMIZER_VALUES

    user = (await db_session.execute(select(User).where(User.id == user_id))).scalar_one()
    user.plan_tier = "free"
    await db_session.flush()

    free_view = (await client.get(BASE, headers=headers)).json()["items"]
    assert free_view and not {i["kind"] for i in free_view} & OPTIMIZER_VALUES
    for method, suffix in (("get", ""), ("post", "/seen"), ("post", "/dismiss")):
        assert (await getattr(client, method)(f"{BASE}/{optimizer_row.id}{suffix}", headers=headers)).status_code == 404

    user.plan_tier = "enterprise"  # an unknown tier is the most restricted one
    await db_session.flush()
    assert not {i["kind"] for i in (await client.get(BASE, headers=headers)).json()["items"]} & OPTIMIZER_VALUES


async def test_expired_items_are_hidden_unless_asked_for(client, db_session):
    headers, household_id, user_id = await home(client, db_session, "rec-expired@example.com")
    rows = await issue(db_session, user_id, household_id)
    for r in rows:
        r.valid_until = datetime.now(timezone.utc) - timedelta(hours=1)
    await db_session.flush()

    assert (await client.get(BASE, headers=headers)).json()["count"] == 0
    everything = (await client.get(f"{BASE}?include_expired=true", headers=headers)).json()["items"]
    assert len(everything) == 3 and all(i["expired"] for i in everything)
