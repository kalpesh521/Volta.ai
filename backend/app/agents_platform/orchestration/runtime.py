"""
Per-request dependencies for the supervisor graph.

The graph is compiled once per process. Everything that belongs to one request (the household,
the user, the database session behind the action service) arrives here through `context=`, never
through module globals and never through the LLM.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from langchain_core.runnables import RunnableConfig

from app.agents_platform.contracts import AgentCall, AgentName, AgentResult
from app.agents_platform.orchestration.partial import ResultCollector
from app.agents_platform.registry.entitlements import Entitlements
from app.agents_platform.registry.flags import FlagSnapshot
from app.agents_platform.registry.prompts import ResolvedPrompts
from app.ai.config import AISettings
from app.ai.llm.gateway import StructuredLLM

if TYPE_CHECKING:  # the cache package imports contracts and guardrails; keep this module import-light
    from app.agents_platform.cache.request import RequestCache


class SpecialistAgent(Protocol):
    """One specialist. It returns a typed result; the supervisor owns deadlines and failures."""

    name: AgentName

    async def run(self, call: AgentCall, *, config: RunnableConfig | None = None) -> AgentResult: ...


@dataclass(frozen=True)
class SupervisorRuntime:
    agents: Mapping[AgentName, SpecialistAgent]
    llm: StructuredLLM
    settings: AISettings
    # What is switched on and which prompt versions run, resolved once per request.
    flags: FlagSnapshot = FlagSnapshot()
    prompts: ResolvedPrompts = ResolvedPrompts()
    # What this user's plan allows. The default allows everything.
    entitlements: Entitlements = Entitlements()
    # The user's saved long-term memory for this request (`memory_facts` output), or empty. It travels as context and
    # never as graph state, so it is never written to a checkpoint. Empty when the feature is off, the input is
    # untrusted or the model is off for this request.
    memory: Mapping[str, Any] = field(default_factory=dict)
    # Results of the agents that have finished, in the order they finished. Request-scoped and never checkpointed: it is
    # what the service reads when the whole-request deadline cancels the graph (partial answer).
    collector: ResultCollector = field(default_factory=ResultCollector)
    # This request's view of the semantic answer cache (docs/multi-agent/21), or None when it is off. Request-scoped like
    # the collector: `synthesize` looks up and records, the service commits at the end. Never checkpointed.
    cache: RequestCache | None = None

    def deadlines(self) -> dict[AgentName, float]:
        return {
            AgentName.ENERGY_INSIGHT: self.settings.AI_ENERGY_AGENT_DEADLINE_SECONDS,
            AgentName.KNOWLEDGE: self.settings.AI_KNOWLEDGE_AGENT_DEADLINE_SECONDS,
            AgentName.DEVICE_ACTION: self.settings.AI_DEVICE_ACTION_AGENT_DEADLINE_SECONDS,
            AgentName.FORECAST: self.settings.AI_FORECAST_AGENT_DEADLINE_SECONDS,
            AgentName.OPTIMIZER: self.settings.AI_OPTIMIZER_AGENT_DEADLINE_SECONDS,
            AgentName.BILL_TARIFF: self.settings.AI_BILL_TARIFF_AGENT_DEADLINE_SECONDS,
            AgentName.MEMORY: self.settings.AI_MEMORY_AGENT_DEADLINE_SECONDS,
            AgentName.AUTOMATION_RULE: self.settings.AI_AUTOMATION_AGENT_DEADLINE_SECONDS,
        }
