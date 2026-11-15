"""
Checkpoint write volume per question and per conversation (tracker 4.6).

Runs a representative set of questions through the real supervisor graph with a scripted (fake) answer model and counts
what the checkpoint saver writes: checkpoints (`put`), batches of pending writes (`put_writes`), the writes in them, and
the serialized bytes. No real model is called.

What is real and what is not:

* real: the supervisor graph, input guard, classification, planner, join, synthesis, output gate; the Forecast, Optimizer
  and Bill & Tariff agents and the Energy Insight agent (real tools and analytics) over a synthetic home with days of
  telemetry (`synthetic_home.py`), so the facts that land in graph state have realistic sizes.
* stubbed: the Knowledge agent (canned passages of typical length) and the Device Action agent (a short proposal text).
  The answer model returns a fixed, realistic-length answer with no numbers in it.

The numbers describe this workload. A deployment with long document passages or longer answers will write more.

The command line is `backend/scripts/measure_checkpoint_volume.py`.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from app.agents_platform.agents.bill_tariff.agent import BillTariffAgent
from app.agents_platform.agents.energy_insight import EnergyInsightAgent
from app.agents_platform.agents.forecast.agent import ForecastAgent
from app.agents_platform.agents.insight_engine import InsightEngine
from app.agents_platform.agents.optimizer.agent import OptimizerAgent
from app.agents_platform.agents.planning_data import AuthorizedData, GatewayPlanningData
from app.agents_platform.contracts import AgentName
from app.agents_platform.evals.stubs import ScriptedLLM, StubAgent
from app.agents_platform.evals.synthetic_home import (
    HOUSEHOLD,
    IST,
    SyntheticGateway,
    build_history,
    seeded_service,
    synthetic_profile,
)
from app.agents_platform.guardrails.input_guard import InputGuard
from app.agents_platform.guardrails.policy import AuthorizedTools
from app.agents_platform.orchestration.runtime import SupervisorRuntime
from app.agents_platform.orchestration.supervisor import build_supervisor
from app.ai.checkpoint_metering import MeteredInMemorySaver, VolumeMeter
from app.ai.config import AISettings
from app.modules.assistant.domain.answers import AnswerDraft
from app.modules.assistant.domain.intents import Intent, IntentClassification
from app.modules.assistant.tools.registry import build_energy_tools

# One question per route the supervisor takes, plus a follow-up. All are decided by rules (no router model call).
QUESTIONS: tuple[str, ...] = (
    "What is my battery level right now?",
    "How much solar will I generate tomorrow?",
    "Why is my grid import high today?",
    "Optimize my battery usage",
    "Estimate my bill next month",
    "What does error code E04 mean on my inverter?",
    "How much did I save today?",
    "Forecast my solar for tomorrow and also why is the battery discharging?",
    "Turn off the water heater",
    "and what about the grid?",
)

# A realistic answer: four fields, a few hundred characters, no digits (so grounding passes first time).
_ANSWER = AnswerDraft(
    observation="Your battery is charging from the solar surplus and the grid is not being used at the moment, which is the efficient way to run the system.",
    explanation="Solar output is above what the house needs, so the extra goes to the battery first and only then to the grid, following the goal you chose when you set up your home.",
    recommendation="Keep heavy appliances such as the washing machine for the middle of the day while the sun is strong, and the battery will be ready for the evening.",
    estimated_impact="Using more of your own solar lowers what you buy from the grid. These are estimates from your recent readings, not guarantees.",
)
_KNOWLEDGE_FACTS = {
    "passages": [
        {"title": "Inverter manual", "section": f"Fault codes {i}", "text": "Code E04 indicates an over-temperature condition in the power stage. " * 8}
        for i in range(3)
    ]
}

DURABILITY_MODES = ("sync", "async", "exit")


@dataclass(frozen=True)
class QuestionVolume:
    question: str
    puts: int
    put_writes: int
    pending_writes: int
    bytes_put: int
    bytes_writes: int

    @property
    def total_bytes(self) -> int:
        return self.bytes_put + self.bytes_writes


def summarize(rows: list[QuestionVolume]) -> dict[str, float]:
    n = max(len(rows), 1)
    return {
        "questions": len(rows),
        "mean_puts": sum(r.puts for r in rows) / n,
        "mean_put_writes": sum(r.put_writes for r in rows) / n,
        "mean_pending_writes": sum(r.pending_writes for r in rows) / n,
        "mean_total_bytes": sum(r.total_bytes for r in rows) / n,
        "max_total_bytes": max((r.total_bytes for r in rows), default=0),
        "total_bytes": sum(r.total_bytes for r in rows),
    }


async def build_runtime(*, settings: AISettings | None = None) -> tuple[SupervisorRuntime, InputGuard, ScriptedLLM]:
    """The supervisor's dependencies over the synthetic home. The model is scripted; nothing leaves the process."""
    settings = settings or AISettings(_env_file=None)
    last_tick = datetime(2026, 11, 14, 12, 0, tzinfo=IST)
    now = last_tick + timedelta(minutes=1)
    service = await seeded_service(build_history(last_tick, days=3, interval_minutes=5))
    gateway = SyntheticGateway(service, HOUSEHOLD, profile=synthetic_profile())
    clock = lambda: now.astimezone(timezone.utc)  # noqa: E731
    llm = ScriptedLLM(answers=[_ANSWER], classification=IntentClassification(primary_intent=Intent.OUT_OF_SCOPE))

    def tools_for(agent: AgentName, question: str):
        return AuthorizedTools(agent, build_energy_tools(gateway, trend_window_minutes=settings.AI_TREND_WINDOW_MINUTES,
                                                         trend_history_limit=settings.AI_TREND_HISTORY_LIMIT))

    engine = InsightEngine(tools_for=tools_for, llm=llm, settings=settings, now=clock)
    data = GatewayPlanningData(gateway)
    agents = {
        AgentName.ENERGY_INSIGHT: EnergyInsightAgent(engine, request_id="measure"),
        AgentName.KNOWLEDGE: StubAgent(AgentName.KNOWLEDGE, facts=_KNOWLEDGE_FACTS),
        AgentName.DEVICE_ACTION: StubAgent(AgentName.DEVICE_ACTION, fallback_reason="device_action"),
        AgentName.FORECAST: ForecastAgent(AuthorizedData(AgentName.FORECAST, data), now=clock, stale_threshold_seconds=settings.AI_STALE_DATA_SECONDS),
        AgentName.OPTIMIZER: OptimizerAgent(AuthorizedData(AgentName.OPTIMIZER, data), now=clock, stale_threshold_seconds=settings.AI_STALE_DATA_SECONDS),
        AgentName.BILL_TARIFF: BillTariffAgent(AuthorizedData(AgentName.BILL_TARIFF, data), now=clock),
    }
    return SupervisorRuntime(agents=agents, llm=llm, settings=settings), InputGuard(settings), llm  # type: ignore[arg-type]


async def run_questions(
    questions: tuple[str, ...] | list[str],
    *,
    saver: BaseCheckpointSaver,
    thread: str,
    durability: str = "async",
    runtime: tuple[SupervisorRuntime, InputGuard, ScriptedLLM] | None = None,
) -> tuple[list[QuestionVolume], dict[str, Any]]:
    """Ask the questions in order on one thread. Returns the volume of each (needs a metering saver) and the last state."""
    graph = build_supervisor(saver)
    rt, guard, _ = runtime or await build_runtime()
    meter = getattr(saver, "meter", None)
    rows: list[QuestionVolume] = []
    final: dict[str, Any] = {}
    for question in questions:
        before = meter.snapshot() if meter is not None else VolumeMeter()
        guarded = guard.inspect(question, request_id="measure")
        final = await graph.ainvoke(
            {"question": guarded.text, "request_id": "measure", "guard": guarded.to_state()},
            context=rt,
            config={"configurable": {"thread_id": thread}},
            durability=durability,  # type: ignore[arg-type]
        )
        used = (meter.snapshot() if meter is not None else VolumeMeter()).since(before)
        rows.append(QuestionVolume(question, used.puts, used.put_writes, used.pending_writes, used.bytes_put, used.bytes_writes))
    return rows, final


async def measure_conversation(questions: tuple[str, ...] | list[str], *, durability: str = "async", saver: BaseCheckpointSaver | None = None) -> list[QuestionVolume]:
    saver = saver or MeteredInMemorySaver(meter=VolumeMeter())
    rows, _ = await run_questions(questions, saver=saver, thread=f"measure-{time.time_ns()}", durability=durability)
    return rows


def conversation_of(turns: int) -> list[str]:
    return [QUESTIONS[i % len(QUESTIONS)] for i in range(turns)]


def as_dict(rows: list[QuestionVolume]) -> list[dict[str, Any]]:
    return [{**asdict(r), "total_bytes": r.total_bytes} for r in rows]
