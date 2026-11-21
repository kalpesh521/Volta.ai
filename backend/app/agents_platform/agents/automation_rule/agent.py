"""
Automation Rule agent (L2 in effect: it writes a record, but the record can do nothing until the user approves it).
An exclusive route.

    "Notify me when the battery drops below 20%"
        → one model call turns the request into the rule format (it only translates)
        → `validate_rule`, the API's own gate; the validator's coded problems go back to the model, at most
          `AI_AUTOMATION_AGENT_MAX_REPAIRS` times
        → `AutomationService.propose`: validated again, dry-run on the home's history, stored `pending_approval`
        → a deterministic answer: the rule in plain words, how often it would have fired, how to approve it

Guarantees, each pinned by a test:

* **Never active.** The agent only calls `propose`, which stores `pending_approval`. It holds no reference to approval,
  to the device-action workflow or to the command outbox, so it cannot create a command, an outbox row or a running rule.
  A rule starts only when the user approves the exact fingerprint they were shown, the same binding as the HTTP API.
* **Never invents a metric.** An unknown metric, or one this home cannot supply, ends in an honest refusal that lists what
  is supported (see `repair.py`); it is not "repaired" into something else.
* **The model writes no user-facing text.** `wording.py` builds the whole reply from engine output. The one model-written
  string a user sees is the rule's name, which the validator restricts to plain text.
* **Bounded.** At most `1 + AI_AUTOMATION_AGENT_MAX_REPAIRS` model calls, inside the agent's single deadline.
"""
from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from functools import partial
from typing import Any, Protocol

from langchain_core.runnables import RunnableConfig

from app.agents_platform.agents.automation_rule import wording
from app.agents_platform.agents.automation_rule.prompt import PROMPT_VERSION, PROMPT_VERSIONS, draft_messages
from app.agents_platform.agents.automation_rule.repair import DraftOutcome, DraftStatus, RepairRequest, draft_rule
from app.agents_platform.agents.automation_rule.schema import RuleDraft
from app.agents_platform.agents.planning_data import PlanningData
from app.agents_platform.automation.context import DRY_RUN_RECORDS, device_names, readings_from, validation_context
from app.agents_platform.automation.readings import Reading
from app.agents_platform.automation.schemas import AutomationOut
from app.agents_platform.automation.service import PENDING, AutomationLimitError
from app.agents_platform.automation.validation import ValidationContext, validate_rule
from app.agents_platform.contracts import AgentCall, AgentName, AgentResult, AgentStatus, AnswerParts
from app.ai.config import AISettings, LLMRole
from app.ai.errors import LLMInvocationError, LLMNotConfiguredError
from app.ai.llm.gateway import StructuredLLM
from app.modules.assistant.graph.state import LLMCallRecord, llm_record

logger = logging.getLogger("volta.agents.automation")

PROPOSED_REASON = "automation_rule_proposed"
UNSUPPORTED_REASON = "automation_rule_unsupported"
EXHAUSTED_REASON = "automation_rule_repair_exhausted"
LIMIT_REASON = "automation_rule_limit"
MODEL_OFF_REASON = "automation_rule_model_off"
MODEL_FAILED_REASON = "automation_rule_model_failed"


class RuleStore(Protocol):
    """The slice of `AutomationService` this agent uses: read the ids in use, and propose. Nothing that approves or runs."""

    async def existing_rule_ids(self, household_id: str) -> frozenset[str]: ...

    async def propose(
        self,
        *,
        user_id: uuid.UUID,
        household_id: str,
        raw: Mapping[str, object],
        context: ValidationContext,
        readings: Sequence[Reading] = (),
        device_names: Mapping[str, str] | None = None,
        source: str = "api",
    ) -> AutomationOut: ...


def _new_rule_id() -> str:
    return f"agent-{uuid.uuid4().hex[:10]}"


class AutomationRuleAgent:
    name = AgentName.AUTOMATION_RULE

    def __init__(
        self,
        *,
        llm: StructuredLLM,
        data: PlanningData,
        store: RuleStore,
        settings: AISettings,
        user_id: uuid.UUID,
        household_id: str,
        new_rule_id: Callable[[], str] = _new_rule_id,
        prompt_version: str = PROMPT_VERSION,
    ) -> None:
        self._llm = llm
        self._data = data
        self._store = store
        self._settings = settings
        self._user_id = user_id
        self._household_id = household_id
        self._new_rule_id = new_rule_id
        if prompt_version not in PROMPT_VERSIONS:  # the registry refuses this at startup; this guards a direct construction
            raise ValueError(f"unknown rules drafting prompt version {prompt_version!r}; known: {', '.join(PROMPT_VERSIONS)}")
        self._prompt_version = prompt_version  # the registry's active `rules` version

    async def run(self, call: AgentCall, *, config: RunnableConfig | None = None) -> AgentResult:
        started = time.perf_counter()
        llm_calls: list[LLMCallRecord] = []

        def result(status: AgentStatus, reason: str, draft: AnswerParts, *, warnings: list[str] | None = None,
                   confidence: str = "high", facts: dict[str, Any] | None = None) -> AgentResult:
            return AgentResult(
                agent=self.name,
                status=status,
                facts=facts or {},
                draft=draft,
                fallback_reason=reason,
                warnings=warnings or [],
                confidence=confidence,  # type: ignore[arg-type]
                live_advice=False,
                llm_calls=llm_calls,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        if not self._llm.is_available(LLMRole.ANSWER):
            return result(AgentStatus.PARTIAL, MODEL_OFF_REASON, wording.model_off())

        profile = self._data.profile()
        live = await self._data.live()
        timezone = live.location.timezone if live is not None and live.location is not None else None
        ctx = validation_context(profile, timezone=timezone)
        ctx = _with_ids(ctx, await self._store.existing_rule_ids(self._household_id))
        names = device_names(profile)
        home_tz = ctx.home_timezone or "Asia/Kolkata"

        async def generate(repair: RepairRequest | None) -> RuleDraft:
            reply = await self._llm.ainvoke(
                LLMRole.ANSWER,
                RuleDraft,
                draft_messages(call.question, ctx, names, timezone=home_tz, repair=repair, version=self._prompt_version),
                config=config,
            )
            llm_calls.append(llm_record(LLMRole.ANSWER, reply))
            return reply.output

        try:
            outcome = await draft_rule(
                generate,
                partial(validate_rule, ctx=ctx),
                max_repairs=self._settings.AI_AUTOMATION_AGENT_MAX_REPAIRS,
                rule_id=self._new_rule_id(),
                timezone=home_tz,
            )
        except (LLMInvocationError, LLMNotConfiguredError) as exc:
            logger.warning("rule drafting model call failed: %s", exc)
            return result(AgentStatus.PARTIAL, MODEL_FAILED_REASON, wording.model_failed(), confidence="low")

        logger.info(
            "automation draft status=%s attempts=%d codes=%s", outcome.status.value, outcome.attempts, ",".join(outcome.problem_codes)
        )
        if outcome.status is DraftStatus.UNSUPPORTED:
            return result(AgentStatus.REFUSED, UNSUPPORTED_REASON, wording.unsupported(outcome, ctx, names))
        if outcome.status is DraftStatus.EXHAUSTED:
            return result(AgentStatus.REFUSED, EXHAUSTED_REASON, wording.exhausted(outcome))
        return await self._store_pending(outcome, ctx, names, has_live=live is not None, result=result)

    async def _store_pending(self, outcome: DraftOutcome, ctx: ValidationContext, names: Mapping[str, str], *,
                             has_live: bool, result: Callable[..., AgentResult]) -> AgentResult:
        assert outcome.rule is not None
        records = await self._data.history(DRY_RUN_RECORDS) if has_live else []
        try:
            stored = await self._store.propose(
                user_id=self._user_id,
                household_id=self._household_id,
                raw=outcome.rule.model_dump(mode="json"),
                context=ctx,
                readings=readings_from(records),
                device_names=names,
                source="agent",
            )
        except AutomationLimitError as exc:
            return result(AgentStatus.REFUSED, LIMIT_REASON, wording.at_limit(exc.message))
        if stored.status != PENDING:  # the one thing this agent must never produce: stop loudly, never report success
            raise RuntimeError(f"automation {stored.id} was stored as {stored.status}, not {PENDING}")
        draft, warnings = wording.proposed(stored)
        return result(
            AgentStatus.OK,
            PROPOSED_REASON,
            draft,
            warnings=warnings,
            confidence="medium",  # the dry run is only as good as the history behind it
            facts={"automation": {"id": str(stored.id), "status": stored.status, "fingerprint": stored.fingerprint}},
        )


def _with_ids(ctx: ValidationContext, ids: frozenset[str]) -> ValidationContext:
    return replace(ctx, existing_rule_ids=frozenset(ctx.existing_rule_ids) | ids)
