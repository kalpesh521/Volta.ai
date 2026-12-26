"""HTTP contract for the v2 assistant. A superset of the v1 response, so a client can switch endpoints."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_serializer

from app.agents_platform.contracts import AgentName, AgentStatus
from app.agents_platform.agents.device_action.schemas import ActionResponse
from app.modules.assistant.schemas import AskRequest, AssistantMeta, AssistantResponse

CONVERSATION_ID_PATTERN = r"^[a-f0-9]{32}$"


class AskV2Request(AskRequest):
    conversation_id: str | None = Field(
        default=None,
        pattern=CONVERSATION_ID_PATTERN,
        description="Id from an earlier response, to continue that conversation. Omit to start a new one.",
    )


class AgentRunOut(BaseModel):
    agent: AgentName
    status: AgentStatus
    latency_ms: int
    confidence: str


class GuardOut(BaseModel):
    """What the input guard decided about the question. Never contains the question's raw personal data."""

    decision: Literal["allow", "review", "block"]
    reason: str | None = Field(default=None, description="Why a question was refused, when it was.")
    categories: list[str] = Field(default_factory=list, description="Injection signals that fired.")
    pii_masked: dict[str, int] = Field(
        default_factory=dict, description="How many values of each personal-data class were masked."
    )
    untrusted: bool = Field(default=False, description="Treated cautiously: no router model, no device action.")


class MonthlyBudgetOut(BaseModel):
    limit: int
    remaining: int = Field(description="Tokens left this month, after this request.")
    resets_in_seconds: int = Field(description="Until the calendar month changes in the service's time zone.")


class BudgetOut(BaseModel):
    tier: str | None = Field(default=None, description="The user's plan tier; absent while plan tiers are switched off.")
    daily_limit: int
    remaining: int = Field(description="Tokens left today, after this request.")
    resets_in_seconds: int
    degraded: bool = Field(default=False, description="True when this answer was written without the model.")
    degraded_reason: str | None = Field(
        default=None,
        description="Why: budget_exhausted (the day), budget_exhausted_monthly (the month) or llm_disabled (kill switch).",
    )
    monthly: MonthlyBudgetOut | None = Field(default=None, description="The tenant's monthly budget; absent when it is off.")

    @model_serializer(mode="wrap")
    def _drop_unset_tier(self, handler):  # type: ignore[no-untyped-def]
        """No `tier` key at all while plan tiers are off, so no response ever names a plan."""
        data = handler(self)
        if isinstance(data, dict) and data.get("tier") is None:
            data.pop("tier", None)
        return data


class CacheOut(BaseModel):
    """Present on an answer reused from the semantic cache (docs/multi-agent/21)."""

    hit: bool = True
    similarity: float = Field(description="Cosine similarity between this question and the cached one.")
    model: str = Field(description="The model that wrote the cached answer.")
    tokens_saved: int = Field(description="Tokens the cached answer's original model call used: what this request did not spend.")


class SupervisorMeta(AssistantMeta):
    cache: CacheOut | None = Field(default=None, description="Set when the answer came from the semantic cache.")


class SupervisorResponse(AssistantResponse):
    conversation_id: str
    route: str = Field(description="single, multi, exclusive, refusal or direct (small talk: a fixed reply, no agent)")
    agents: list[AgentRunOut]
    guard: GuardOut | None = None
    budget: BudgetOut | None = None
    meta: SupervisorMeta
    proposal: ActionResponse | None = Field(
        default=None,
        description="A device action waiting for confirmation. Confirm it with /assistant/actions/{id}/confirm.",
    )
