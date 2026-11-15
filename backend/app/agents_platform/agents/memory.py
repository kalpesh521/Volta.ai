"""
Memory agent (L1: writes one user-visible fact, only because the user said "remember ..."). An exclusive route.

"Remember that I run the washing machine after 11 am" is a command, not a question. It is recognised by rules before
routing (`orchestration/command_intents.py`), runs alone, and answers itself:

* **No model.** The reply is the memory service's fixed wording, built from the masked text it stored. The result
  carries a `fallback_reason`, which is how the synthesizer knows the draft is the answer and must not be rewritten.
* **Masked.** The question reaching this agent is the input guard's output: personal data is already replaced by
  tokens, and the service screens and masks it again. The stored text and the reply never hold the raw value.
* **A refusal is an answer.** A fact that looks like an instruction, a card or secret, a duplicate, a full store: all
  come back as a normal reply that says why. Only a database failure is an error.
* **Scoped.** The agent is built per request with this user's id and this home; there is no argument to change either.

Whether a message is allowed to save at all (an untrusted, grey-zone message never is) is decided by the planner before
this agent is dispatched.
"""
from __future__ import annotations

import time
import uuid
from typing import Protocol

from langchain_core.runnables import RunnableConfig

from app.agents_platform.contracts import AgentCall, AgentName, AgentResult, AgentStatus, AnswerParts
from app.agents_platform.memory_store.service import PAGE_HINT, RememberOutcome

SAVED_REASON = "memory_saved"
DUPLICATE_REASON = "memory_duplicate"
NOTHING_REASON = "memory_nothing_to_save"


class Rememberer(Protocol):
    """The slice of `ChatMemory` this agent needs, so it can be tested without a database."""

    async def remember(self, user_id: uuid.UUID, household_id: str, question: str) -> RememberOutcome | None: ...


class MemoryAgent:
    name = AgentName.MEMORY

    def __init__(self, memory: Rememberer, *, user_id: uuid.UUID, household_id: str) -> None:
        self._memory = memory
        self._user_id = user_id
        self._household_id = household_id

    async def run(self, call: AgentCall, *, config: RunnableConfig | None = None) -> AgentResult:
        started = time.perf_counter()
        outcome = await self._memory.remember(self._user_id, self._household_id, call.question)
        status, reason, draft = _wording(outcome)
        return AgentResult(
            agent=self.name,
            status=status,
            draft=draft,
            fallback_reason=reason,
            confidence="high",
            live_advice=False,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


def _wording(outcome: RememberOutcome | None) -> tuple[AgentStatus, str, AnswerParts]:
    if outcome is None:  # the planner sent a message the command parser no longer accepts: say so, save nothing
        return (
            AgentStatus.REFUSED,
            NOTHING_REASON,
            AnswerParts(
                observation="I did not find anything to remember in that message.",
                explanation="Nothing was saved.",
                recommendation='Say it as one short fact, for example "Remember that I run the washing machine after 11 am".',
                estimated_impact="None.",
            ),
        )
    if outcome.saved or outcome.duplicate:
        return (
            AgentStatus.OK,
            DUPLICATE_REASON if outcome.duplicate else SAVED_REASON,
            AnswerParts(
                observation=outcome.reply.removesuffix(PAGE_HINT).strip(),
                explanation="It is kept for you and this home only, and I use it to tailor my answers. It is never treated as an instruction.",
                recommendation=PAGE_HINT,
                estimated_impact="None. Your home and your devices were not changed.",
            ),
        )
    return (
        AgentStatus.REFUSED,
        outcome.error_code or "memory_rejected",
        AnswerParts(
            observation=outcome.reply,
            explanation="Nothing was saved.",
            recommendation='Rephrase it as a short fact about your home, or manage what is saved on the "What Suryaa remembers" page.',
            estimated_impact="None. Nothing was changed.",
        ),
    )
