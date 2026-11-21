"""
Graph state and per-request runtime context.

State holds only JSON-serialisable values so a LangGraph checkpointer
(conversation memory, human-in-the-loop) can be added without migration.
Request-scoped dependencies live in `AssistantRuntime`, injected through
`context_schema`, so the graph itself is compiled once per process.
"""
from __future__ import annotations

import operator
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from langchain_core.tools import BaseTool

from app.ai.config import AISettings, LLMRole
from app.ai.llm.gateway import StructuredLLM, StructuredResult
from app.modules.assistant.tools.registry import ToolName

Route = Literal["generate", "ground", "fallback", "finalize"]


class ToolCallRecord(TypedDict):
    name: str
    status: Literal["ok", "unavailable", "timeout", "error"]
    latency_ms: int


class LLMCallRecord(TypedDict):
    role: str
    model: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    # Present only when model routing chose the model (doc 20): the tier that served the call and the rule that chose it.
    tier: NotRequired[str]
    route_reason: NotRequired[str]


def llm_record(role: LLMRole, result: StructuredResult[Any]) -> LLMCallRecord:
    record = LLMCallRecord(
        role=role.value,
        model=result.model,
        latency_ms=result.latency_ms,
        input_tokens=result.usage.input_tokens,
        output_tokens=result.usage.output_tokens,
        total_tokens=result.usage.total_tokens,
    )
    if result.tier is not None:  # routed: keys absent otherwise, so an unrouted record is exactly what it always was
        record["tier"] = result.tier
        record["route_reason"] = result.route_reason or ""
    return record


class AssistantState(TypedDict, total=False):
    question: str
    request_id: str

    intents: list[str]
    appliance: str | None
    classification_method: str

    planned_tools: list[str]
    planned_analytics: list[str]
    planned_details: list[str]
    requires_telemetry: bool
    live_advice: bool

    tool_results: dict[str, dict[str, Any]]
    tool_calls: list[ToolCallRecord]

    context: dict[str, Any]
    prompt_context: dict[str, Any]
    prompt_analytics: dict[str, Any]
    prompt_freshness: dict[str, Any]
    context_reductions: list[str]
    analytics: dict[str, Any]
    freshness: dict[str, Any]
    route: Route
    fallback_reason: str | None

    answer: dict[str, str]
    grounding: dict[str, Any]
    llm_used: bool
    confidence: str

    warnings: Annotated[list[str], operator.add]
    llm_calls: Annotated[list[LLMCallRecord], operator.add]
    errors: Annotated[list[str], operator.add]


@dataclass(frozen=True)
class AssistantRuntime:
    tools: Mapping[ToolName, BaseTool]
    llm: StructuredLLM
    settings: AISettings
    now: Callable[[], datetime]
