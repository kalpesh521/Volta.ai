"""
A partial answer when the whole-request deadline expires (tracker 3.7).

`AI_SUPERVISOR_DEADLINE_SECONDS` used to turn every expiry into a 504, even when most of the work was done: two agents
had returned their verified facts and the third, or the answer model, was slow. This module lets the service answer
with what finished instead.

How the finished work is found. LangGraph applies the parallel agent branches' updates only when the whole step has
completed, so a cancelled step leaves nothing in the graph's own state, and with `durability="exit"` there is no
intermediate checkpoint to read either (and `async` writes it in the background, so it is not reliable at the moment of
cancellation). Two request-scoped sources are used instead, neither of which touches a checkpoint:

* the **snapshot**: the last `values` chunk the service saw while streaming the graph (guard verdict, classification,
  plan, warnings): the state as it stood before the step that was cancelled;
* the **collector** (`ResultCollector`): every agent node hands its result to it as it finishes.

The merge is deterministic and never calls a model: the finished agents' own drafts, merged exactly as the
"model switched off" path does, then the same finalisation every answer gets (freshness stamp, stale caution,
citations, personal-data redaction, warnings, confidence), then three additions: a sentence in the explanation and a
warning saying part of the question timed out, and confidence capped at `medium`. The agents that did not finish
appear in `agents` with status `timeout`.

When no agent finished with a usable result there is nothing to merge: `build_partial_state` returns None and the
caller keeps the 504.

Known limits (doc 18 §12): tokens spent by a call that was cancelled mid-flight are not counted (the provider may
still bill them); the turn is not added to the conversation's follow-up memory (the graph never reached `finalize`).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.agents_platform.contracts import AgentResult, AgentStatus, Plan
from app.agents_platform.orchestration.synthesis import merge_drafts, usable
from app.ai.config import AISettings

DEADLINE_PARTIAL = "deadline_partial"

_CONFIDENCE_RANK = {"low": 0, "medium": 1, "high": 2}


class ResultCollector:
    """Agent results as they finish. Plain dicts (`AgentResult.model_dump(mode="json")`), the shape graph state holds."""

    def __init__(self) -> None:
        self._results: list[dict[str, Any]] = []

    def add(self, result: dict[str, Any]) -> None:
        self._results.append(result)

    @property
    def results(self) -> list[dict[str, Any]]:
        return list(self._results)


def _timeout_note(missing: Sequence[str]) -> str:
    if missing:
        names = ", ".join(name.replace("_", " ") for name in missing)
        return (
            f"Part of your question took too long ({names}), so this answer covers only what finished. "
            "Please ask the rest again."
        )
    return "Writing the full explanation took too long, so this shows the verified facts only."


def build_partial_state(
    snapshot: Mapping[str, Any] | None,
    finished: Sequence[Mapping[str, Any]],
    settings: AISettings,
) -> dict[str, Any] | None:
    """
    The final state a timed-out request would have had, or None when no agent finished usefully.

    `snapshot` is the last graph state seen before the deadline, `finished` the collector's results. The returned state
    is complete enough for `to_response` and for the service's accounting: every key `finalize` sets is present.
    """
    from app.agents_platform.orchestration.nodes import finalize_turn  # nodes imports runtime, which imports this module

    state: dict[str, Any] = dict(snapshot or {})
    plan = Plan.model_validate(state.get("plan") or {})
    if plan.refusal or not plan.calls:
        return None  # the plan was not even made, or nothing was meant to run: there is no partial work

    results = [AgentResult.model_validate(r) for r in finished]
    good = usable(results)
    if not good:
        return None

    done = {r.agent for r in results}
    missing = [call.agent for call in plan.calls if call.agent not in done]
    results += [AgentResult.failed(agent, AgentStatus.TIMEOUT) for agent in missing]
    state["results"] = [r.model_dump(mode="json") for r in results]

    answer = merge_drafts(good).model_dump()
    note = _timeout_note([agent.value for agent in missing])
    answer["explanation"] = f"{answer['explanation']} {note}".strip()
    state.update(
        answer=answer,
        llm_used=False,
        fallback_reason=DEADLINE_PARTIAL,
        grounding=None,
        output_violations=[],
    )
    final = finalize_turn(state, settings)  # type: ignore[arg-type]
    state.update(final)
    # A deadline can never leave the user fully confident: cap at `medium` even when every planned agent finished.
    if _CONFIDENCE_RANK.get(state["confidence"], 0) > _CONFIDENCE_RANK["medium"]:
        state["confidence"] = "medium"
    state["warnings"] = [
        "Part of your question timed out, so this answer may be incomplete.",
        *final["warnings"],
    ]
    return state


__all__ = ["DEADLINE_PARTIAL", "ResultCollector", "build_partial_state"]
