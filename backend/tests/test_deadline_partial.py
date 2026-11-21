"""
Partial answers on the whole-request deadline (tracker 3.7) and the supervisor durability setting (Y15).

Three layers: the pure merge (`build_partial_state`), the graph (what a cancelled run leaves readable, under every
durability mode), and HTTP (the real service: `ask` and `stream`, charging, the lock, the 504 when nothing finished).
"""
from __future__ import annotations

import asyncio

import pytest
from httpx import AsyncClient
from langgraph.checkpoint.memory import InMemorySaver

from app.agents_platform.api.deps import get_supervisor_graph
from app.agents_platform.contracts import AgentName, AgentResult, AgentStatus, AnswerParts, Plan
from app.agents_platform.evals.stubs import StubAgent, default_stub_agents
from app.agents_platform.orchestration.partial import DEADLINE_PARTIAL, ResultCollector, build_partial_state
from app.agents_platform.orchestration.runtime import SupervisorRuntime
from app.agents_platform.orchestration.supervisor import build_supervisor
from app.agents_platform.service import SupervisorService
from app.ai.config import AISettings
from app.modules.assistant.deps import get_assistant_settings, get_structured_llm
from app.modules.assistant.graph.state import LLMCallRecord
from main import app
from tests.assistant_helpers import FakeStructuredLLM
from tests.test_assistant_api import _home
from tests.test_supervisor_api import STREAM, V2, ask_v2, parse_sse
from tests.test_supervisor_graph import BOTH_Q, ENERGY_Q, settings

TWO_PART_Q = BOTH_Q  # knowledge + energy_insight
DRAFT = AnswerParts(
    observation="Your battery is at 62%.",
    explanation="It is charging from solar.",
    recommendation="Keep going.",
    estimated_impact="None.",
)


def plan_of(*agents: AgentName) -> dict:
    from app.agents_platform.contracts import AgentCall

    return Plan(calls=tuple(AgentCall(agent=a, question="q", deadline_seconds=5) for a in agents)).model_dump(mode="json")


def result_of(agent: AgentName, status: AgentStatus = AgentStatus.OK, *, confidence="high", draft=DRAFT, **extra) -> dict:
    return AgentResult(
        agent=agent, status=status, facts={"marker": agent.value}, draft=draft, confidence=confidence, live_advice=False, **extra
    ).model_dump(mode="json")


def snapshot(*agents: AgentName) -> dict:
    return {
        "question": "q",
        "plan": plan_of(*agents),
        "intents": ["battery"],
        "classification_method": "rules",
        "guard": {"decision": "allow"},
        "turns": [],
    }


# --- the pure merge -------------------------------------------------------------------------------


def test_one_finished_agent_gives_a_deterministic_answer_with_a_timeout_warning_and_medium_confidence():
    state = build_partial_state(
        snapshot(AgentName.ENERGY_INSIGHT, AgentName.KNOWLEDGE), [result_of(AgentName.ENERGY_INSIGHT)], settings()
    )

    assert state is not None
    assert state["fallback_reason"] == DEADLINE_PARTIAL and state["llm_used"] is False
    assert state["confidence"] == "medium"
    assert "Your battery is at 62%." in state["answer"]["observation"]
    assert "took too long (knowledge)" in state["answer"]["explanation"]
    assert state["answer"]["data_time"] == "unavailable"  # the same finalisation every answer gets
    assert state["warnings"][0].startswith("Part of your question timed out")
    assert any("knowledge" in w and "could not be loaded" in w for w in state["warnings"])
    by_agent = {r["agent"]: r["status"] for r in state["results"]}
    assert by_agent == {"energy_insight": "ok", "knowledge": "timeout"}


def test_the_agents_that_did_not_finish_are_listed_as_timed_out_in_plan_order():
    state = build_partial_state(
        snapshot(AgentName.KNOWLEDGE, AgentName.ENERGY_INSIGHT, AgentName.FORECAST),
        [result_of(AgentName.ENERGY_INSIGHT)],
        settings(),
    )
    assert [r["agent"] for r in state["results"]] == ["energy_insight", "knowledge", "forecast"]
    assert "took too long (knowledge, forecast)" in state["answer"]["explanation"]


def test_when_every_agent_finished_but_the_model_timed_out_the_note_says_so_and_confidence_is_still_capped():
    state = build_partial_state(snapshot(AgentName.ENERGY_INSIGHT), [result_of(AgentName.ENERGY_INSIGHT)], settings())
    assert state["fallback_reason"] == DEADLINE_PARTIAL
    assert "Writing the full explanation took too long" in state["answer"]["explanation"]
    assert state["confidence"] == "medium"  # the agent said "high"; a deadline can never leave it there
    assert not any("could not be loaded" in w for w in state["warnings"])


def test_a_low_confidence_agent_stays_low():
    state = build_partial_state(
        snapshot(AgentName.ENERGY_INSIGHT), [result_of(AgentName.ENERGY_INSIGHT, confidence="low")], settings()
    )
    assert state["confidence"] == "low"


@pytest.mark.parametrize(
    "finished",
    [
        [],
        [AgentResult.failed(AgentName.ENERGY_INSIGHT, AgentStatus.ERROR).model_dump(mode="json")],
        [AgentResult.failed(AgentName.ENERGY_INSIGHT, AgentStatus.TIMEOUT).model_dump(mode="json")],
        [AgentResult.failed(AgentName.ENERGY_INSIGHT, AgentStatus.DISABLED).model_dump(mode="json")],
    ],
)
def test_nothing_usable_finished_means_no_partial_answer(finished):
    assert build_partial_state(snapshot(AgentName.ENERGY_INSIGHT, AgentName.KNOWLEDGE), finished, settings()) is None


def test_no_plan_yet_or_a_refusal_plan_means_no_partial_answer():
    done = [result_of(AgentName.ENERGY_INSIGHT)]
    assert build_partial_state(None, done, settings()) is None
    assert build_partial_state({"question": "q"}, done, settings()) is None
    refusal = {**snapshot(), "plan": Plan(refusal="out_of_scope").model_dump(mode="json")}
    assert build_partial_state(refusal, done, settings()) is None


def test_tokens_an_agent_spent_stay_in_the_result_so_they_are_still_charged():
    call = LLMCallRecord(
        role="answer", model="m", input_tokens=100, output_tokens=50, total_tokens=150, latency_ms=1
    )
    state = build_partial_state(
        snapshot(AgentName.AUTOMATION_RULE, AgentName.ENERGY_INSIGHT),
        [result_of(AgentName.AUTOMATION_RULE, llm_calls=[call])],
        settings(),
    )
    assert state["results"][0]["llm_calls"][0]["total_tokens"] == 150


def test_the_collector_returns_a_copy_so_a_caller_cannot_change_what_was_collected():
    collector = ResultCollector()
    collector.add({"agent": "knowledge"})
    collector.results.append({"agent": "forged"})
    assert collector.results == [{"agent": "knowledge"}]


# --- the graph: what a cancelled run leaves readable, under every durability mode ------------------


@pytest.mark.parametrize("durability", ["sync", "async", "exit"])
async def test_a_cancelled_run_leaves_the_finished_results_and_the_plan_readable_under_every_durability(durability):
    agents = default_stub_agents()
    agents[AgentName.KNOWLEDGE] = StubAgent(AgentName.KNOWLEDGE, delay=5.0)  # still running at the deadline
    runtime = SupervisorRuntime(agents=agents, llm=_scripted(), settings=settings())
    graph = build_supervisor(InMemorySaver())
    last = None
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.5):
            async for _, chunk in graph.astream(
                {"question": TWO_PART_Q, "request_id": "r"},
                context=runtime,
                config={"configurable": {"thread_id": f"t-{durability}"}},
                stream_mode=["values"],
                durability=durability,
            ):
                last = chunk

    assert last is not None and Plan.model_validate(last["plan"]).route == "multi"
    assert "results" not in last or not last["results"], "LangGraph applies a parallel step's updates only when all finish"
    assert [r["agent"] for r in runtime.collector.results] == ["energy_insight"]

    state = build_partial_state(last, runtime.collector.results, runtime.settings)
    assert state is not None and state["fallback_reason"] == DEADLINE_PARTIAL
    assert {r["agent"]: r["status"] for r in state["results"]} == {"energy_insight": "ok", "knowledge": "timeout"}


def _scripted():
    from app.agents_platform.evals.stubs import ScriptedLLM

    return ScriptedLLM()


async def test_a_conversation_continues_after_a_cancelled_turn():
    """The cancelled run may leave a checkpoint behind (more under `async` than `exit`); the next question must still work."""
    for durability in ("sync", "async", "exit"):
        agents = default_stub_agents()
        slow = StubAgent(AgentName.KNOWLEDGE, delay=5.0)
        agents[AgentName.KNOWLEDGE] = slow
        runtime = SupervisorRuntime(agents=agents, llm=_scripted(), settings=settings())
        graph = build_supervisor(InMemorySaver())
        config = {"configurable": {"thread_id": "same"}}
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.4):
                await graph.ainvoke({"question": TWO_PART_Q, "request_id": "r1"}, context=runtime, config=config, durability=durability)
        agents[AgentName.KNOWLEDGE] = StubAgent(AgentName.KNOWLEDGE)
        again = await graph.ainvoke({"question": ENERGY_Q, "request_id": "r2"}, context=runtime, config=config, durability=durability)
        assert [r["agent"] for r in again["results"]] == ["energy_insight"], durability
        assert again["answer"]["observation"], durability


# --- HTTP: the real service ------------------------------------------------------------------------


@pytest.fixture
def fake_llm(client: AsyncClient) -> FakeStructuredLLM:
    fake = FakeStructuredLLM()
    app.dependency_overrides[get_structured_llm] = lambda: fake
    return fake


def configure(monkeypatch, *, deadline: float = 1.0, durability: str = "exit", slow=(AgentName.KNOWLEDGE,), tokens: int = 0):
    """Real service and graph; the named agents are replaced by ones that outlast the deadline."""
    app.dependency_overrides[get_assistant_settings] = lambda: AISettings(
        _env_file=None, AI_SUPERVISOR_DEADLINE_SECONDS=deadline, AI_SUPERVISOR_DURABILITY=durability
    )
    real = SupervisorService._build_agents

    def build(self, *args, **kwargs):  # whatever the real signature is: this wrapper only swaps agents afterwards
        agents = real(self, *args, **kwargs)
        for name in slow:
            agents[name] = StubAgent(name, delay=30.0)
        if tokens:
            call = LLMCallRecord(
                role="answer", model="stub", input_tokens=tokens - 10, output_tokens=10, total_tokens=tokens, latency_ms=1
            )
            agents[AgentName.FORECAST] = StubAgent(
                AgentName.FORECAST,
                build=lambda c: AgentResult(
                    agent=AgentName.FORECAST, status=AgentStatus.OK, facts={"forecast": {"x": 1}}, draft=DRAFT,
                    confidence="high", llm_calls=[call],
                ),
            )
        return agents

    monkeypatch.setattr(SupervisorService, "_build_agents", build)


@pytest.mark.parametrize("durability", ["sync", "async", "exit"])
async def test_ask_answers_with_what_finished_when_the_deadline_expires(client, fake_llm, monkeypatch, durability):
    configure(monkeypatch, durability=durability)
    headers, _, _ = await _home(client, f"partial-ask-{durability}@example.com")

    body = await ask_v2(client, headers, TWO_PART_Q)

    assert body["meta"]["fallback_reason"] == DEADLINE_PARTIAL and body["meta"]["llm_used"] is False
    assert body["confidence"] in ("medium", "low")
    assert body["route"] == "multi"
    statuses = {a["agent"]: a["status"] for a in body["agents"]}
    assert statuses["knowledge"] == "timeout" and statuses["energy_insight"] in ("ok", "partial")
    assert body["warnings"][0].startswith("Part of your question timed out")
    assert "took too long (knowledge)" in body["answer"]["explanation"]
    assert body["answer"]["observation"]  # the energy agent's own verified words
    assert fake_llm.roles_called() == [], "no model is called to write a partial answer"


async def test_ask_keeps_the_504_when_nothing_finished(client, fake_llm, monkeypatch):
    configure(monkeypatch, slow=(AgentName.KNOWLEDGE, AgentName.ENERGY_INSIGHT))
    headers, _, _ = await _home(client, "partial-none@example.com")

    response = await client.post(V2, json={"question": TWO_PART_Q}, headers=headers)

    assert response.status_code == 504
    assert response.json()["error"]["code"] == "assistant_timeout"


async def test_a_partial_answer_is_still_charged_to_the_budget_and_releases_the_conversation_lock(
    client, fake_llm, monkeypatch
):
    configure(monkeypatch, slow=(AgentName.KNOWLEDGE,), tokens=150)
    headers, _, _ = await _home(client, "partial-charge@example.com")
    # A conversation that already exists is locked while a question runs (a brand-new one cannot race), so start one.
    seed = await ask_v2(client, headers, ENERGY_Q)
    conversation = seed["conversation_id"]
    before = seed["budget"]["remaining"]

    partial = await ask_v2(
        client, headers, "Forecast my solar for tomorrow and what does fault code E04 mean?", conversation_id=conversation
    )

    assert partial["meta"]["fallback_reason"] == DEADLINE_PARTIAL
    assert partial["meta"]["usage"]["total_tokens"] == 150
    assert partial["budget"]["remaining"] == before - 150, "the partial answer's tokens were not debited"

    # The lock was released: the same conversation takes the next question at once (a held lock is a 409).
    configure(monkeypatch, slow=())
    again = await client.post(V2, json={"question": ENERGY_Q, "conversation_id": conversation}, headers=headers)
    assert again.status_code == 200, again.text
    assert again.json()["budget"]["remaining"] < before - 150


async def test_stream_ends_with_a_final_event_carrying_the_partial_answer(client, db_scope, fake_llm, monkeypatch):
    configure(monkeypatch)
    headers, _, _ = await _home(client, "partial-stream@example.com")

    response = await client.post(STREAM, json={"question": TWO_PART_Q}, headers=headers)

    assert response.status_code == 200
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[-1] == "final" and "error" not in names
    final = events[-1][1]
    assert final["meta"]["fallback_reason"] == DEADLINE_PARTIAL
    assert final["warnings"][0].startswith("Part of your question timed out")


async def test_stream_keeps_the_error_event_when_nothing_finished(client, db_scope, fake_llm, monkeypatch):
    configure(monkeypatch, slow=(AgentName.KNOWLEDGE, AgentName.ENERGY_INSIGHT))
    headers, _, _ = await _home(client, "partial-stream-none@example.com")

    response = await client.post(STREAM, json={"question": TWO_PART_Q}, headers=headers)

    events = parse_sse(response.text)
    assert events[-1][0] == "error" and events[-1][1]["code"] == "assistant_timeout"


async def test_a_question_that_finishes_in_time_is_not_touched(client, fake_llm, monkeypatch):
    configure(monkeypatch, deadline=20.0, slow=())
    headers, _, _ = await _home(client, "partial-normal@example.com")
    body = await ask_v2(client, headers, ENERGY_Q)
    assert body["meta"]["fallback_reason"] is None and body["meta"]["llm_used"] is True


# --- Y15: the durability setting reaches both call sites -------------------------------------------


class _SpyGraph:
    """Delegates to the real graph and records the `durability` each `astream` call was given."""

    def __init__(self, graph) -> None:
        self._graph = graph
        self.durabilities: list[str] = []

    def astream(self, *args, **kwargs):
        self.durabilities.append(kwargs.get("durability"))
        return self._graph.astream(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._graph, name)


@pytest.mark.parametrize("durability", ["sync", "async", "exit"])
async def test_the_durability_setting_reaches_both_the_ask_and_the_stream_call_site(
    client, db_scope, fake_llm, monkeypatch, durability
):
    spy = _SpyGraph(get_supervisor_graph())
    app.dependency_overrides[get_supervisor_graph] = lambda: spy
    configure(monkeypatch, deadline=20.0, durability=durability, slow=())
    headers, _, _ = await _home(client, f"durability-{durability}@example.com")

    await ask_v2(client, headers, ENERGY_Q)
    assert spy.durabilities == [durability]
    response = await client.post(STREAM, json={"question": ENERGY_Q}, headers=headers)
    assert parse_sse(response.text)[-1][0] == "final"
    assert spy.durabilities == [durability, durability]


def test_durability_defaults_to_exit_and_a_typo_fails_startup():
    assert AISettings(_env_file=None).AI_SUPERVISOR_DURABILITY == "exit"
    with pytest.raises(ValueError):
        AISettings(_env_file=None, AI_SUPERVISOR_DURABILITY="asnyc")


async def test_the_final_state_is_still_checkpointed_under_exit(client, fake_llm, monkeypatch, db_session):
    """`exit` skips the intermediate checkpoints, not the last one: the follow-up memory (`turns`) must survive."""
    from sqlalchemy import select

    from app.agents_platform.conversations import AssistantConversation, thread_id_for

    configure(monkeypatch, deadline=20.0, durability="exit", slow=())
    headers, _, _ = await _home(client, "exit-final@example.com")
    body = await ask_v2(client, headers, ENERGY_Q)
    row = (
        await db_session.execute(select(AssistantConversation).where(AssistantConversation.id == body["conversation_id"]))
    ).scalar_one()
    stored = await get_supervisor_graph().aget_state({"configurable": {"thread_id": thread_id_for(row)}})
    assert [t["question"] for t in stored.values["turns"]] == [ENERGY_Q]
