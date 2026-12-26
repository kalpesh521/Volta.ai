"""HTTP contracts for the assistant API."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.ai.config import ai_settings
from app.core.text import plain_dashes
from app.modules.assistant.domain.answer_format import LEGACY_FORMAT, AnswerFormat


class AskRequest(BaseModel):
    question: str = Field(
        min_length=2,
        max_length=ai_settings.AI_MAX_QUESTION_CHARS,
        examples=["Should I run the washing machine now?"],
    )

    @field_validator("question", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return " ".join(value.split()) if isinstance(value, str) else value


class AssistantAnswer(BaseModel):
    """
    One answer. Read `summary` first: it answers the question in one or two sentences. `format` says which of the
    other fields matter (see `domain/answer_format.py`); the four older fields stay for v1 clients and may be empty.
    """

    format: AnswerFormat = LEGACY_FORMAT
    summary: str = ""
    observation: str = ""
    explanation: str = ""
    recommendation: str = ""
    estimated_impact: str = ""
    data_time: str

    @field_validator("summary", "observation", "explanation", "recommendation", "estimated_impact")
    @classmethod
    def _plain_punctuation(cls, value: str) -> str:
        """Model-written text often leans on em dashes; the user reads plain punctuation instead."""
        return plain_dashes(value)


class EvidenceOut(BaseModel):
    """One input value the answer was worked out from, for the "How I worked this out" panel. Built by code, not the model."""

    label: str
    value: float | str
    unit: str | None = None


class SourceOut(BaseModel):
    document_id: str
    title: str
    doc_type: str
    page: int | None = None
    score: float
    excerpt: str


class FreshnessOut(BaseModel):
    status: Literal["fresh", "stale", "missing"]
    data_time: str | None = None
    age_seconds: int | None = None
    threshold_seconds: int


class ToolCallOut(BaseModel):
    name: str
    status: Literal["ok", "unavailable", "timeout", "error"]
    latency_ms: int


class UsageOut(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class GroundingOut(BaseModel):
    """Result of checking the answer's numbers against the facts the model was given."""

    mode: Literal["observe", "enforce"]
    checked: int
    ungrounded: list[str] = Field(default_factory=list)


class AssistantMeta(BaseModel):
    request_id: str
    llm_used: bool
    model: str | None = None
    classification_method: str
    fallback_reason: str | None = None
    prompt_version: str
    # "control" or "canary" while a prompt canary runs (tracker 5.4b); absent when none does. v2 only.
    prompt_arm: str | None = None
    # Model routing (doc 20), v2 only: the tier that wrote the answer (fast | standard | strong | default) and the rule
    # that chose it. Absent (null) when routing is off or no model wrote the answer.
    model_tier: str | None = None
    route_reason: str | None = None
    latency_ms: int
    usage: UsageOut
    tool_calls: list[ToolCallOut]
    grounding: GroundingOut | None = None


class AssistantResponse(BaseModel):
    household_id: str
    question: str
    answer: AssistantAnswer
    confidence: Literal["high", "medium", "low"]
    warnings: list[str]
    intents: list[str]
    appliance: str | None = None
    tools_used: list[str]
    analytics_used: list[str]
    data_freshness: FreshnessOut
    sources: list[SourceOut] = Field(default_factory=list)
    evidence: list[EvidenceOut] = Field(
        default_factory=list, description="The input values behind the answer, for display. Empty for chat replies."
    )
    meta: AssistantMeta


class ModelStatusOut(BaseModel):
    provider: str
    model: str
    available: bool


class AssistantStatusOut(BaseModel):
    enabled: bool
    mode: Literal["llm", "deterministic"]
    answer_model: ModelStatusOut
    router_model: ModelStatusOut
    fallback_model: ModelStatusOut | None = None
    prompt_version: str
