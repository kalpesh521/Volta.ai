"""
Model routing over HTTP (doc 20): the service routes the request's model calls, the response says which tier answered,
and the admin platform page shows the routing table. Real API, database and graph; only the model is faked.
"""
from __future__ import annotations

import json
from dataclasses import replace

from httpx import AsyncClient

from app.agents_platform.api.deps import get_platform
from app.agents_platform.platform import build_platform
from app.ai.config import AISettings, LLMRole, ModelTarget
from app.modules.assistant.deps import get_structured_llm
from main import app
from tests.assistant_helpers import FakeStructuredLLM
from tests.test_assistant_api import _home
from tests.test_knowledge_api import _promote
from tests.test_supervisor_api import BATTERY_Q, ask_v2

ADMIN = "/v2/assistant/admin"
TIERS = json.dumps({"fast": ["groq:fast-m"], "standard": ["openrouter:standard-m"], "strong": ["anthropic:strong-m"]})


class TargetedFake(FakeStructuredLLM):
    """The usual fake, able to call a named model (what routing needs). Records which model each call went to."""

    def __init__(self) -> None:
        super().__init__()
        self.targets: list[str] = []

    def role_target(self, role: LLMRole) -> ModelTarget:
        return ModelTarget(provider="google_genai", model="role-model")

    def fallback_target(self) -> ModelTarget | None:
        return None

    async def ainvoke_target(self, target, role, schema, messages, *, config=None):
        self.targets.append(f"{target.provider}:{target.model}")
        return replace(await self.ainvoke(role, schema, messages, config=config), model=target.model)


def use(**overrides) -> TargetedFake:
    fake = TargetedFake()
    platform = build_platform(AISettings(_env_file=None, **overrides))
    app.dependency_overrides[get_structured_llm] = lambda: fake
    app.dependency_overrides[get_platform] = lambda: platform
    return fake


async def test_a_routed_request_is_answered_by_the_tier_the_policy_chose(client: AsyncClient):
    fake = use(AI_ROUTING_TIERS=TIERS)
    headers, _, _ = await _home(client, "routing-on@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    assert fake.targets == ["openrouter:standard-m"]
    assert body["meta"]["llm_used"] is True and body["meta"]["model"] == "standard-m"
    assert body["meta"]["model_tier"] == "standard" and body["meta"]["route_reason"] == "simple"


async def test_without_tiers_the_request_is_exactly_as_before(client: AsyncClient):
    fake = use()
    headers, _, _ = await _home(client, "routing-off@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    assert fake.targets == [] and body["meta"]["model"] == "fake-answer"
    assert body["meta"]["model_tier"] is None and body["meta"]["route_reason"] is None


async def test_the_admin_platform_page_shows_the_routing_table(client: AsyncClient, db_session):
    use(AI_ROUTING_TIERS=TIERS)
    email = "routing-admin@example.com"
    headers, _, _ = await _home(client, email)
    await _promote(db_session, email)
    routing = (await client.get(f"{ADMIN}/platform", headers=headers)).json()["routing"]
    assert routing["enabled"] is True and routing["tiers"]["strong"] == ["anthropic:strong-m"]
    assert routing["strong_plans"] == ["plus"] and routing["breakers"] == {}

    use()
    routing = (await client.get(f"{ADMIN}/platform", headers=headers)).json()["routing"]
    assert routing["enabled"] is False
