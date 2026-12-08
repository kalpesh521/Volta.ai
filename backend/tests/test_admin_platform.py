"""Admin platform page data: where each flag value comes from, and the real counts behind GET /v2/assistant/admin/stats."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.agents_platform.api.admin import flag_sources, ist_day_start
from app.agents_platform.api.deps import get_platform
from app.agents_platform.conversations import ConversationRepository
from app.agents_platform.history.models import AssistantMessage
from app.agents_platform.platform import build_platform
from app.agents_platform.registry.flags import LLM_FLAG, MEMORY_READ_FLAG, FlagSnapshot
from app.ai.config import AISettings
from app.modules.assistant.deps import get_structured_llm
from main import app
from tests.assistant_helpers import FakeStructuredLLM
from tests.test_admin_tier import user_row
from tests.test_assistant_api import _home
from tests.test_knowledge_api import _promote

ADMIN = "/v2/assistant/admin"


@pytest.fixture(autouse=True)
def platform(client):
    app.dependency_overrides[get_structured_llm] = lambda: FakeStructuredLLM()
    built = build_platform(AISettings(_env_file=None, AI_FLAGS_DISABLED=MEMORY_READ_FLAG))
    app.dependency_overrides[get_platform] = lambda: built
    return built


def test_flag_sources_mark_only_values_that_differ_from_the_baseline():
    baseline = frozenset({MEMORY_READ_FLAG})
    assert flag_sources(FlagSnapshot(baseline), baseline)[MEMORY_READ_FLAG] == "environment"
    assert flag_sources(FlagSnapshot(baseline), baseline)[LLM_FLAG] == "environment"
    overridden = flag_sources(FlagSnapshot(frozenset({LLM_FLAG})), baseline)
    assert overridden[LLM_FLAG] == "override" and overridden[MEMORY_READ_FLAG] == "override"


def test_the_day_starts_at_midnight_in_india():
    # 20:00 UTC on 3 Dec is 01:30 IST on 4 Dec, so the day began at 18:30 UTC on 3 Dec.
    assert ist_day_start(datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 3, 18, 30, tzinfo=timezone.utc)
    assert ist_day_start(datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 2, 18, 30, tzinfo=timezone.utc)


async def test_platform_reports_flag_sources_and_a_reset_returns_to_the_baseline(client, db_session):
    headers, _, _ = await _home(client, "flags-admin@example.com")
    await _promote(db_session, "flags-admin@example.com")

    body = (await client.get(f"{ADMIN}/platform", headers=headers)).json()
    assert body["flags"][MEMORY_READ_FLAG] is False and body["flag_sources"][MEMORY_READ_FLAG] == "environment"

    await client.put(f"{ADMIN}/flags/{MEMORY_READ_FLAG}", json={"enabled": True}, headers=headers)
    body = (await client.get(f"{ADMIN}/platform", headers=headers)).json()
    assert body["flags"][MEMORY_READ_FLAG] is True and body["flag_sources"][MEMORY_READ_FLAG] == "override"

    await client.delete(f"{ADMIN}/flags/{MEMORY_READ_FLAG}", headers=headers)
    body = (await client.get(f"{ADMIN}/platform", headers=headers)).json()
    assert body["flags"][MEMORY_READ_FLAG] is False and body["flag_sources"][MEMORY_READ_FLAG] == "environment"


async def test_stats_are_real_counts_and_admin_only(client, db_session):
    admin_headers, _, _ = await _home(client, "stats-admin@example.com")
    await _promote(db_session, "stats-admin@example.com")
    user_headers, household_id, _ = await _home(client, "stats-user@example.com")
    user = await user_row(db_session, "stats-user@example.com")
    ref = await ConversationRepository(db_session).open(None, user_id=user.id, household_id=household_id)
    now = datetime.now(timezone.utc)
    for created in (now, now, now - timedelta(days=2)):
        db_session.add(
            AssistantMessage(
                conversation_id=ref.id, user_id=user.id, household_id=household_id, question="q", answer_json="{}",
                route="v2", confidence="high", created_at=created,
            )
        )
    await db_session.flush()

    assert (await client.get(f"{ADMIN}/stats")).status_code == 401
    assert (await client.get(f"{ADMIN}/stats", headers=user_headers)).status_code == 403
    response = await client.get(f"{ADMIN}/stats", headers=admin_headers)

    assert response.status_code == 200
    body = response.json()
    assert (body["users"], body["homes"], body["homes_set_up"]) == (2, 2, 2)
    assert (body["ai_questions_today"], body["ai_users_today"]) == (2, 1)
