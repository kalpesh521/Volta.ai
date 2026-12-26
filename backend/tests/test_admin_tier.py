"""
The admin endpoint that changes a user's plan tier (tracker 5.6a): who may call it, what it validates, that it is audited,
and that it takes effect on the user's very next request (nothing caches the tier).
"""
from __future__ import annotations

import logging
import uuid

import pytest
from sqlalchemy import select

from app.agents_platform.api.deps import get_platform
from app.agents_platform.platform import build_platform
from app.ai.config import AISettings
from app.core.metrics import ADMIN_TIER_CHANGES
from app.models.user import User
from app.modules.assistant.deps import get_structured_llm
from main import app
from tests.assistant_helpers import FakeStructuredLLM
from tests.test_assistant_api import _home
from tests.test_knowledge_api import _promote
from tests.test_supervisor_api import BATTERY_Q, ask_v2

ADMIN = "/v2/assistant/admin"


@pytest.fixture(autouse=True)
def platform(client):
    app.dependency_overrides[get_structured_llm] = lambda: FakeStructuredLLM()
    built = build_platform(
        AISettings(
            _env_file=None, PLAN_TIERS_ENABLED=True, AI_BUDGET_DAILY_TOKENS_FREE=1000, AI_BUDGET_DAILY_TOKENS_PLUS=5000
        )
    )
    app.dependency_overrides[get_platform] = lambda: built
    return built


async def user_row(db_session, email: str) -> User:
    return (await db_session.execute(select(User).where(User.email == email))).scalar_one()


def url(user: User) -> str:
    return f"{ADMIN}/users/{user.id}/tier"


async def admin_and_user(client, db_session, tag: str):
    admin_headers, _, _ = await _home(client, f"tier-admin-{tag}@example.com")
    await _promote(db_session, f"tier-admin-{tag}@example.com")
    user_headers, _, _ = await _home(client, f"tier-user-{tag}@example.com")
    return admin_headers, user_headers, await user_row(db_session, f"tier-user-{tag}@example.com")


async def test_only_an_admin_can_read_or_change_a_tier(client, db_session):
    _, user_headers, user = await admin_and_user(client, db_session, "auth")

    for method in (client.get, lambda u, headers=None: client.put(u, json={"tier": "plus"}, headers=headers)):
        assert (await method(url(user))).status_code == 401  # no token
        assert (await method(url(user), headers=user_headers)).status_code == 403  # a plain user, even for themselves

    await db_session.refresh(user)
    assert user.plan_tier == "free", "a user cannot promote themselves"


async def test_an_admin_moves_a_user_to_plus_and_it_applies_to_the_next_request(client, db_session):
    admin, user_headers, user = await admin_and_user(client, db_session, "move")
    before = await ask_v2(client, user_headers, BATTERY_Q)
    assert before["budget"]["tier"] == "free" and before["budget"]["daily_limit"] == 1000

    response = await client.put(url(user), json={"tier": "plus"}, headers=admin)

    assert response.status_code == 200
    body = response.json()
    assert (body["tier"], body["previous_tier"]) == ("plus", "free")
    assert (body["daily_limit"], body["monthly_limit"]) == (5000, 4_000_000)
    after = await ask_v2(client, user_headers, BATTERY_Q)  # same token, no restart, no cache to expire
    assert after["budget"]["tier"] == "plus" and after["budget"]["daily_limit"] == 5000
    # What the user already spent today stays spent: the move changes the limits, not the counter.
    assert after["budget"]["remaining"] == 5000 - 2 * 180

    back = await client.put(url(user), json={"tier": "free"}, headers=admin)
    assert back.json()["tier"] == "free"
    assert (await ask_v2(client, user_headers, BATTERY_Q))["budget"]["tier"] == "free"


async def test_the_tier_name_is_trimmed_and_case_insensitive(client, db_session):
    admin, _, user = await admin_and_user(client, db_session, "case")
    response = await client.put(url(user), json={"tier": "  PLUS "}, headers=admin)
    assert response.status_code == 200 and response.json()["tier"] == "plus"
    await db_session.refresh(user)
    assert user.plan_tier == "plus"  # stored in canonical form


@pytest.mark.parametrize("bad", ["enterprise", "", "plus;drop table users", "premium", "0"])
async def test_an_unknown_tier_is_a_400_and_changes_nothing(client, db_session, bad):
    admin, _, user = await admin_and_user(client, db_session, f"bad{abs(hash(bad)) % 10_000}")

    response = await client.put(url(user), json={"tier": bad}, headers=admin)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unknown_tier"
    assert "free" in response.json()["error"]["message"] and "plus" in response.json()["error"]["message"]
    await db_session.refresh(user)
    assert user.plan_tier == "free"


async def test_a_malformed_body_or_user_id_is_a_400(client, db_session):
    admin, _, user = await admin_and_user(client, db_session, "malformed")
    assert (await client.put(url(user), json={}, headers=admin)).status_code == 400
    assert (await client.put(url(user), json={"tier": None}, headers=admin)).status_code == 400
    assert (await client.put(f"{ADMIN}/users/not-a-uuid/tier", json={"tier": "plus"}, headers=admin)).status_code == 400


async def test_an_unknown_user_is_a_404(client, db_session):
    admin, _, _ = await admin_and_user(client, db_session, "ghost")
    response = await client.put(f"{ADMIN}/users/{uuid.uuid4()}/tier", json={"tier": "plus"}, headers=admin)
    assert response.status_code == 404 and response.json()["error"]["code"] == "user_not_found"
    assert (await client.get(f"{ADMIN}/users/{uuid.uuid4()}/tier", headers=admin)).status_code == 404


async def test_every_change_is_logged_with_the_admin_and_counted(client, db_session, caplog):
    admin, _, user = await admin_and_user(client, db_session, "audit")
    admin_user = await user_row(db_session, "tier-admin-audit@example.com")
    counter = ADMIN_TIER_CHANGES.labels(from_tier="free", to_tier="plus")
    before = counter._value.get()

    with caplog.at_level(logging.WARNING, logger="volta.agents.admin"):
        await client.put(url(user), json={"tier": "plus"}, headers=admin)

    line = next(r.getMessage() for r in caplog.records if "plan tier changed" in r.getMessage())
    assert f"admin={admin_user.id}" in line and f"user={user.id}" in line and "from=free" in line and "to=plus" in line
    assert counter._value.get() == before + 1


async def test_a_rejected_change_is_neither_logged_as_a_change_nor_counted(client, db_session, caplog):
    admin, _, user = await admin_and_user(client, db_session, "noaudit")
    with caplog.at_level(logging.WARNING, logger="volta.agents.admin"):
        await client.put(url(user), json={"tier": "enterprise"}, headers=admin)
    assert not [r for r in caplog.records if "plan tier changed" in r.getMessage()]


async def test_the_tier_view_shows_limits_and_usage_today_and_this_month(client, db_session):
    admin, user_headers, user = await admin_and_user(client, db_session, "view")
    await ask_v2(client, user_headers, BATTERY_Q)

    view = (await client.get(url(user), headers=admin)).json()

    assert view["tier"] == "free" and view["previous_tier"] is None
    assert (view["daily_limit"], view["daily_used"]) == (1000, 180)
    assert view["monthly_limit"] == 600_000 and view["monthly_used"] == 180


async def test_an_unknown_tier_already_in_the_database_is_shown_as_free(client, db_session):
    admin, _, user = await admin_and_user(client, db_session, "legacy")
    user.plan_tier = "enterprise-gold"
    await db_session.commit()
    assert (await client.get(url(user), headers=admin)).json()["tier"] == "free"


async def test_the_platform_status_shows_the_monthly_budget_and_the_reservation(client, db_session):
    admin, _, _ = await admin_and_user(client, db_session, "status")
    status = (await client.get(f"{ADMIN}/platform", headers=admin)).json()
    assert status["budget"]["monthly_tokens"] == {"free": 600_000, "plus": 4_000_000}
    assert status["budget"]["reserve_tokens"] == 2000
    assert status["online"] == {"judge_sample_rate": 0.0, "canary": {"prompt_version": "", "fraction": 0.0}}
