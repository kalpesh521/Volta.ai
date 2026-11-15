"""
The worker side of online judging: score a queued sample with the L3 judge, under hard call caps, and record the result.

Reuses the offline harness rather than copying it: the rubric and judge prompt (`evals/judge/rubric.py`), the deterministic
checks (`evals/judge/deterministic.py`) and the structured verdict. What is new is only what a long-running process needs:

* **Two hard caps on real calls**, both checked *before* a call is sent and charged when it is sent (a failed request can still
  be billed): `AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN` through the existing `ModelCallBudget`, and `AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY`
  in the platform store, so a restart does not reset the day. The daily check **fails closed**: if the store cannot say, nothing
  is scored. (Everything else in the platform fails open; this is the one place where a cache outage must not spend money.)
* **Three model errors in a row stop the worker** (`ConsecutiveErrorsStop`), so a wrong key cannot walk through the caps.
* **Metrics and a JSONL file.** Scores go to `volta_judge_score`; the hard checks, which are free, are recorded even for a
  sample the cap skipped. The file holds ids, versions and scores; the masked question and answer only if
  `AI_JUDGE_SAMPLE_LOG_TEXT` is on.

The judge is not calibrated against humans (tracker 3.5, Y8): read these scores as a trend between arms, not as a level.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.agents_platform.budgets.store import BudgetStore
from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.evals.judge.deterministic import run_checks
from app.agents_platform.evals.judge.rubric import CRITERIA, JudgeVerdict, judge_messages
from app.agents_platform.online.sample import OnlineSample
from app.ai.config import AISettings, LLMRole
from app.ai.errors import LLMInvocationError, LLMNotConfiguredError
from app.ai.llm.gateway import StructuredLLM
from app.core.metrics import (
    JUDGE_HARD_FAILURES,
    JUDGE_SAMPLES,
    JUDGE_SCORE,
    JUDGE_SKIPPED_BY_CAP,
    LLM_TOKENS,
)

logger = logging.getLogger("volta.agents.judge")

MAX_CONSECUTIVE_ERRORS = 3
_MODEL_ERRORS = (LLMInvocationError, LLMNotConfiguredError)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CallCap:
    """Permission to send one judge call. `try_charge` is the only way to get it."""

    def __init__(
        self,
        per_run: ModelCallBudget,
        store: BudgetStore,
        per_day: int,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._run = per_run
        self._store = store
        self._per_day = per_day
        self._clock = clock

    def _key(self) -> str:
        return f"judge:{self._clock():%Y%m%d}"

    async def try_charge(self) -> bool:
        if not self._run.can_afford(1):
            return False
        key = self._key()
        used = await self._store.used(key)
        if used is None or used >= self._per_day:  # unreadable counts as spent: this is spend, so it fails closed
            return False
        if not await self._store.add(key, 1):
            return False
        self._run.charge(1)
        return True


@dataclass
class Outcome:
    outcome: str  # scored | skipped_cap | judge_error
    scores: dict[str, int] | None = None
    hard_failures: list[str] = field(default_factory=list)
    soft_failures: list[str] = field(default_factory=list)
    tokens: int = 0
    judge_model: str | None = None


class JsonlSink:
    """Appends one JSON object per line. A write error is logged and swallowed: the file is a convenience."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    async def write(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"

        def append() -> None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(line)

        try:
            await asyncio.to_thread(append)
        except OSError:
            logger.warning("judge sample log not written: %s", self._path, exc_info=True)


class OnlineJudge:
    def __init__(
        self,
        llm: StructuredLLM,
        cap: CallCap,
        settings: AISettings,
        sink: JsonlSink | None = None,
        *,
        judge_model: str = "",
    ) -> None:
        self._llm = llm
        self._cap = cap
        self._log_text = settings.AI_JUDGE_SAMPLE_LOG_TEXT
        self._sink = sink
        self._judge_model = judge_model
        self.consecutive_errors = 0

    @property
    def should_stop(self) -> bool:
        return self.consecutive_errors >= MAX_CONSECUTIVE_ERRORS

    async def score(self, sample: OnlineSample) -> Outcome:
        checks = run_checks(
            sample.answer,
            question=sample.question,
            facts=sample.facts,
            analytics=sample.analytics,
            freshness=sample.freshness,
        )
        hard = [c.name for c in checks if c.hard]
        soft = [c.name for c in checks if not c.hard]
        for name in hard:
            JUDGE_HARD_FAILURES.labels(check=name).inc()

        if not await self._cap.try_charge():
            JUDGE_SKIPPED_BY_CAP.inc()
            return await self._record(sample, Outcome("skipped_cap", hard_failures=hard, soft_failures=soft))

        messages = judge_messages(
            question=sample.question,
            facts=sample.facts,
            analytics=sample.analytics,
            freshness=sample.freshness,
            answer=sample.answer,
        )
        try:
            result = await self._llm.ainvoke(LLMRole.JUDGE, JudgeVerdict, messages)
        except _MODEL_ERRORS as exc:
            self.consecutive_errors += 1
            JUDGE_SAMPLES.labels(outcome="judge_error").inc()
            logger.warning("online judge call failed (%d in a row): %s", self.consecutive_errors, exc)
            return await self._record(sample, Outcome("judge_error", hard_failures=hard, soft_failures=soft))
        self.consecutive_errors = 0

        scores = result.output.scores()
        for criterion in CRITERIA:
            JUDGE_SCORE.labels(
                criterion=criterion.value, prompt_version=sample.prompt_version, arm=sample.arm
            ).observe(scores[criterion.value])
        JUDGE_SAMPLES.labels(outcome="scored").inc()
        LLM_TOKENS.labels(model=result.model, direction="input").inc(result.usage.input_tokens)
        LLM_TOKENS.labels(model=result.model, direction="output").inc(result.usage.output_tokens)
        return await self._record(
            sample,
            Outcome(
                "scored", scores=scores, hard_failures=hard, soft_failures=soft,
                tokens=result.usage.total_tokens, judge_model=result.model,
            ),
        )

    async def _record(self, sample: OnlineSample, outcome: Outcome) -> Outcome:
        if self._sink is not None:
            record: dict[str, Any] = {
                "ts": utc_now().isoformat(timespec="seconds"),
                "sample_id": sample.sample_id,
                "request_id": sample.request_id,
                "route": sample.route,
                "prompt_version": sample.prompt_version,
                "arm": sample.arm,
                "answer_model": sample.answer_model,
                "facts_sha": sample.facts_sha,
                **asdict(outcome),
            }
            if self._log_text:
                record.update(question=sample.question, answer=sample.answer)
            await self._sink.write(record)
        return outcome
