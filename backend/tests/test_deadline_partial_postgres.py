"""
A run cancelled by the whole-request deadline on the real Postgres checkpointer (opt-in), under every durability mode.

    TEST_POSTGRES_URL=postgresql+asyncpg://user:pass@localhost:5434/db pytest tests/test_deadline_partial_postgres.py

What it proves that the in-memory tests cannot: cancelling a graph that is writing to Postgres neither hangs nor leaves the
thread unusable, the finished agents' results are still available to the partial answer, and the next question on the same
conversation works. Each test creates its own schema and drops it.
"""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest

from app.agents_platform.contracts import AgentName
from app.agents_platform.evals.stubs import ScriptedLLM, StubAgent, default_stub_agents
from app.agents_platform.orchestration.partial import build_partial_state
from app.agents_platform.orchestration.runtime import SupervisorRuntime
from app.agents_platform.orchestration.supervisor import build_supervisor
from app.ai.checkpointer import CheckpointerProvider, libpq_conninfo
from app.ai.config import AISettings

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set")
TWO_PART = "What does fault code E04 mean and how is my battery?"


@pytest.fixture
async def provider():
    schema = f"lg_part_{uuid.uuid4().hex[:8]}"
    settings = AISettings(
        _env_file=None, AI_CHECKPOINT_BACKEND="postgres", AI_CHECKPOINT_DATABASE_URL=POSTGRES_URL, AI_CHECKPOINT_SCHEMA=schema
    )
    started = CheckpointerProvider()
    await started.start(settings, auto_setup=True)
    yield started
    await started.stop()
    import psycopg
    from psycopg import sql

    async with await psycopg.AsyncConnection.connect(libpq_conninfo(POSTGRES_URL), autocommit=True) as conn:
        await conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))


@pytest.mark.parametrize("durability", ["sync", "async", "exit"])
async def test_a_cancelled_run_gives_a_partial_answer_and_the_conversation_continues(provider, durability):
    agents = default_stub_agents()
    agents[AgentName.KNOWLEDGE] = StubAgent(AgentName.KNOWLEDGE, delay=30.0)
    runtime = SupervisorRuntime(agents=agents, llm=ScriptedLLM(), settings=AISettings(_env_file=None))
    graph = build_supervisor(provider.saver)
    config = {"configurable": {"thread_id": f"chat:{durability}:{uuid.uuid4().hex}"}}
    last = None
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(1.0):
            async for _, chunk in graph.astream(
                {"question": TWO_PART, "request_id": "r1"}, context=runtime, config=config,
                stream_mode=["values"], durability=durability,
            ):
                last = chunk

    state = build_partial_state(last, runtime.collector.results, runtime.settings)
    assert state is not None and state["fallback_reason"] == "deadline_partial"
    assert {r["agent"]: r["status"] for r in state["results"]} == {"energy_insight": "ok", "knowledge": "timeout"}

    agents[AgentName.KNOWLEDGE] = StubAgent(AgentName.KNOWLEDGE)
    again = await asyncio.wait_for(
        graph.ainvoke({"question": "Why is the battery discharging?", "request_id": "r2"}, context=runtime, config=config,
                      durability=durability),
        timeout=10,
    )
    assert [r["agent"] for r in again["results"]] == ["energy_insight"] and again["answer"]["observation"]
