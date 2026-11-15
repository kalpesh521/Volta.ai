"""
Parse, normalise, validate and repair a drafted rule. Pure: no I/O, no model, no clock.

The model translates language into the rule format; it does not get the last word. Everything it returns goes through
`validate_rule`, the same gate the HTTP API uses, and the validator's coded problems are sent back for at most
`max_repairs` further attempts. Three decisions live here because they are safety decisions, not prompt wording:

* **The model never picks the rule's identity or timezone.** `normalise` overwrites `id`, `dsl_version`, `enabled` and
  `timezone` with values the agent controls, which removes a whole class of avoidable validator failures.
* **An invented metric is not repaired.** If the draft names a metric outside the closed vocabulary (or one this home
  cannot supply), a "repair" would swap in some other metric and quietly change what the user asked for. The outcome is
  `UNSUPPORTED` and the agent says what is supported instead.
* **The repair count is a hard cap.** Attempts are `1 + max_repairs`, never more, whatever the validator says.
"""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.agents_platform.agents.automation_rule.schema import RuleDraft
from app.agents_platform.automation.dsl import DSL_VERSION, Rule
from app.agents_platform.automation.validation import RuleProblem, RuleValidationError

MAX_RULE_JSON_CHARS = 8_000

# Problems a model cannot repair without changing what the user asked for.
UNREPAIRABLE_CODES = frozenset({"unknown_metric", "metric_unavailable"})


class DraftStatus(StrEnum):
    VALID = "valid"
    UNSUPPORTED = "unsupported"  # outside the vocabulary: say what is supported, do not guess
    EXHAUSTED = "exhausted"  # still invalid after the allowed repairs


@dataclass(frozen=True)
class RepairRequest:
    """What the model is shown on a repair attempt: its own previous draft and every problem the validator found."""

    previous_json: str
    problems: list[dict[str, str]]


@dataclass(frozen=True)
class DraftOutcome:
    status: DraftStatus
    rule: Rule | None = None
    problems: tuple[RuleProblem, ...] = ()
    attempts: int = 0  # model calls made

    @property
    def problem_codes(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(p.code for p in self.problems))


Generate = Callable[[RepairRequest | None], Awaitable[RuleDraft]]
Validate = Callable[[dict[str, Any]], Rule]


def parse_draft(draft: RuleDraft) -> dict[str, Any]:
    """The draft's JSON document as a dict, or `RuleValidationError` (so the repair loop treats it like any other problem)."""
    text = draft.rule_json.strip()
    if not text:
        raise RuleValidationError([RuleProblem("not_json", "$", "rule_json is empty; return the rule as one JSON object")])
    if len(text) > MAX_RULE_JSON_CHARS:
        raise RuleValidationError(
            [RuleProblem("rule_too_large", "$", f"rule_json is longer than {MAX_RULE_JSON_CHARS} characters; make the rule smaller")]
        )
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        raise RuleValidationError([RuleProblem("not_json", "$", "rule_json is not valid JSON; return one JSON object")]) from None
    if not isinstance(value, dict):
        raise RuleValidationError([RuleProblem("not_an_object", "$", "a rule must be a JSON object")])
    return value


def normalise(raw: dict[str, Any], *, rule_id: str, timezone: str) -> dict[str, Any]:
    """The draft with the fields the agent, not the model, controls."""
    return {**raw, "id": rule_id, "dsl_version": DSL_VERSION, "enabled": True, "timezone": timezone}


async def draft_rule(
    generate: Generate,
    validate: Validate,
    *,
    max_repairs: int,
    rule_id: str,
    timezone: str,
) -> DraftOutcome:
    """Ask for a rule, validate it, and repair it up to `max_repairs` times from the validator's problems."""
    request: RepairRequest | None = None
    problems: tuple[RuleProblem, ...] = ()
    attempts = 0
    for attempt in range(1, max(0, max_repairs) + 2):
        attempts = attempt
        draft = await generate(request)
        if not draft.supported:
            return DraftOutcome(DraftStatus.UNSUPPORTED, attempts=attempts)
        try:
            rule = validate(normalise(parse_draft(draft), rule_id=rule_id, timezone=timezone))
        except RuleValidationError as error:
            problems = tuple(error.problems)
            if any(p.code in UNREPAIRABLE_CODES for p in problems):
                return DraftOutcome(DraftStatus.UNSUPPORTED, problems=problems, attempts=attempts)
            request = RepairRequest(previous_json=draft.rule_json[:MAX_RULE_JSON_CHARS], problems=error.to_dicts())
            continue
        return DraftOutcome(DraftStatus.VALID, rule=rule, attempts=attempts)
    return DraftOutcome(DraftStatus.EXHAUSTED, problems=problems, attempts=attempts)
