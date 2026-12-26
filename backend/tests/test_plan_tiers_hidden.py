"""
Plan tiers hidden (tracker Y-07): with `PLAN_TIERS_ENABLED` off, the default, no user meets a plan.

* every user may use every agent and the bill what-if, whatever `users.plan_tier` says;
* no response names a tier (the answer's budget block, `/auth/me`, the data export);
* the admin tier endpoints answer 404, even for an admin, and are not in the API schema;
* the token budget still applies, the same for everyone (the `_FREE` limits).

With the flag on, the old behaviour is pinned by test_admin_tier.py, test_planning_agents_api.py,
test_supervisor_guardrails_api.py and test_recommender_*.py; the on-side checks here are the counterparts of the above.
"""
from __future__ import annotations

import json

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.agents_platform.api.deps import get_platform
from app.agents_platform.api.recommendations import optimizer_allowed
from app.agents_platform.budgets.tiers import Tier, user_tier
from app.agents_platform.platform import build_platform
from app.ai.config import AISettings, ai_settings
from app.models.user import User
from app.modules.assistant.deps import get_structured_llm
from main import app
from tests.assistant_helpers import FakeStructuredLLM
from tests.test_assistant_api import _home
from tests.test_knowledge_api import _promote
from tests.test_planning_agents_api import planning_home
from tests.test_supervisor_api import BATTERY_Q, ask_v2

TIER_PATH = "/v2/assistant/admin/users/{user_id}/tier"


def use_platform(**overrides) -> None:
    platform = build_platform(AISettings(_env_file=None, **overrides))
    app.dependency_overrides[get_platform] = lambda: platform


@pytest.fixture
def fake_llm(client: AsyncClient) -> FakeStructuredLLM:
    fake = FakeStructuredLLM()
    app.dependency_overrides[get_structured_llm] = lambda: fake
    use_platform()
    return fake


def test_the_switch_is_off_by_default_and_then_everyone_runs_under_one_tier():
    off = AISettings(_env_file=None)
    assert off.PLAN_TIERS_ENABLED is False
    assert {user_tier(stored, off) for stored in ("plus", "free", None, "enterprise")} == {Tier.FREE}
    on = AISettings(_env_file=None, PLAN_TIERS_ENABLED=True)
    assert user_tier("plus", on) is Tier.PLUS and user_tier("enterprise", on) is Tier.FREE


async def test_a_free_user_gets_the_optimizer_when_tiers_are_off(client, db_session, fake_llm):
    headers = await planning_home(client, db_session, "hidden-optimize-free@example.com", tier="free")

    body = await ask_v2(client, headers, "Optimize my battery usage")

    assert body["agents"][0]["agent"] == "optimizer" and body["agents"][0]["status"] == "ok"
    assert body["meta"]["fallback_reason"] != "plan_required"
    assert "plus" not in json.dumps(body).lower(), "no plan is named anywhere in the answer"


async def test_a_free_user_gets_the_what_if_scenario_when_tiers_are_off(client, db_session, fake_llm):
    headers = await planning_home(client, db_session, "hidden-whatif-free@example.com", tier="free")

    body = await ask_v2(client, headers, "What if I add 2 kWp of solar, how much would my bill drop?")

    assert '"what_if"' in fake_llm.last_prompt()
    assert not any("Plus" in w or "upgrade" in w.lower() for w in body["warnings"])


async def test_the_same_free_user_is_refused_once_tiers_are_on(client, db_session, fake_llm):
    use_platform(PLAN_TIERS_ENABLED=True)
    headers = await planning_home(client, db_session, "hidden-optimize-on@example.com", tier="free")

    body = await ask_v2(client, headers, "Optimize my battery usage")

    assert body["agents"][0]["status"] == "refused" and body["meta"]["fallback_reason"] == "plan_required"


async def test_the_budget_still_applies_to_everyone_without_naming_a_tier(client, db_session, fake_llm):
    use_platform(AI_BUDGET_DAILY_TOKENS_FREE=1000, AI_BUDGET_DAILY_TOKENS_PLUS=50_000)
    email = "hidden-budget@example.com"
    headers, _, _ = await _home(client, email)
    user = (await db_session.execute(select(User).where(User.email == email))).scalar_one()
    user.plan_tier = "plus"  # a stored tier changes nothing while tiers are off
    await db_session.commit()

    body = await ask_v2(client, headers, BATTERY_Q)

    assert "tier" not in body["budget"]
    assert body["budget"]["daily_limit"] == 1000, "one budget for everyone: the conservative free limit"


async def test_the_budget_names_the_tier_once_tiers_are_on(client, fake_llm):
    use_platform(PLAN_TIERS_ENABLED=True)
    headers, _, _ = await _home(client, "hidden-budget-on@example.com")

    body = await ask_v2(client, headers, BATTERY_Q)

    assert body["budget"]["tier"] == "free"


async def test_the_admin_tier_endpoints_are_404_even_for_an_admin(client, db_session, fake_llm):
    admin, _, _ = await _home(client, "hidden-admin@example.com")
    await _promote(db_session, "hidden-admin@example.com")
    _, _, _ = await _home(client, "hidden-target@example.com")
    target = (await db_session.execute(select(User).where(User.email == "hidden-target@example.com"))).scalar_one()
    url = TIER_PATH.format(user_id=target.id)

    for response in (
        await client.get(url, headers=admin),
        await client.put(url, json={"tier": "plus"}, headers=admin),
        await client.put(url, json={"tier": "plus"}),  # no token: still 404, the path does not exist
    ):
        assert response.status_code == 404 and response.json() == {"detail": "Not Found"}

    await db_session.refresh(target)
    assert target.plan_tier == "free"

    status = (await client.get("/v2/assistant/admin/platform", headers=admin)).json()["budget"]
    assert "plus" not in json.dumps(status), "the operator page shows one budget, not one per tier"


async def test_the_admin_tier_endpoints_work_once_tiers_are_on(client, db_session, fake_llm):
    use_platform(PLAN_TIERS_ENABLED=True)
    admin, _, _ = await _home(client, "hidden-admin-on@example.com")
    await _promote(db_session, "hidden-admin-on@example.com")
    _, _, _ = await _home(client, "hidden-target-on@example.com")
    target = (await db_session.execute(select(User).where(User.email == "hidden-target-on@example.com"))).scalar_one()

    response = await client.put(TIER_PATH.format(user_id=target.id), json={"tier": "plus"}, headers=admin)

    assert response.status_code == 200 and response.json()["tier"] == "plus"


def test_the_admin_tier_endpoints_are_not_in_the_api_schema():
    assert ai_settings.PLAN_TIERS_ENABLED is False  # the process default the schema was built with
    app.openapi_schema = None  # build it fresh
    paths = app.openapi()["paths"]
    assert TIER_PATH not in paths
    assert "/v2/assistant/admin/platform" in paths, "the rest of the admin API is still documented"


async def test_no_user_response_names_a_plan(client, db_session, monkeypatch):
    headers, _, _ = await _home(client, "hidden-me@example.com")

    me = (await client.get("/auth/me", headers=headers)).json()
    assert "plan_tier" not in me and "tier" not in me

    export = json.loads((await client.get("/auth/me/export", headers=headers)).content)
    assert "plan_tier" not in export["profile"]

    monkeypatch.setattr(ai_settings, "PLAN_TIERS_ENABLED", True)
    export = json.loads((await client.get("/auth/me/export", headers=headers)).content)
    assert export["profile"]["plan_tier"] == "free", "with tiers on, the user's own data includes their plan"


def test_recommendations_keep_optimizer_items_for_a_free_user_when_tiers_are_off(monkeypatch):
    user = User(email="x@example.com", name="x", plan_tier="free")
    assert optimizer_allowed(user) is True
    monkeypatch.setattr(ai_settings, "PLAN_TIERS_ENABLED", True)
    assert optimizer_allowed(user) is False
