"""
The API side of online judging: decide, build, and hand a sample to the queue without ever getting in the request's way.

    `offer()` is called once per finished request. It returns at once. Everything that could be slow (the queue write, which
    for Redis is a network call) runs in a background task with its own short timeout. Nothing it does can raise into the
    caller: an error is logged and counted (`volta_judge_samples_total{outcome="error"}`) and the request carries on.

The rate (`AI_JUDGE_SAMPLE_RATE`, default 0 = off) applies to *eligible* answers: refusals, untrusted inputs, answers the
model did not write and answers that used saved memory are never sampled whatever the rate (see `sample.py`).
"""
from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable, Mapping
from typing import Any

from app.agents_platform.online.queue import SampleQueue
from app.agents_platform.online.sample import OnlineSample, Skip, build_sample, skip_reason
from app.ai.config import AISettings
from app.core.metrics import JUDGE_SAMPLES

logger = logging.getLogger("volta.agents.judge")

PUSH_TIMEOUT_SECONDS = 0.25


class JudgeSampler:
    def __init__(
        self,
        queue: SampleQueue,
        settings: AISettings,
        *,
        rng: Callable[[], float] = random.random,
        push_timeout_seconds: float = PUSH_TIMEOUT_SECONDS,
    ) -> None:
        self._queue = queue
        self._settings = settings
        self._rng = rng
        self._timeout = push_timeout_seconds
        self._tasks: set[asyncio.Task[None]] = set()

    def offer(
        self,
        *,
        state: Mapping[str, Any],
        route: str,
        request_id: str,
        prompt_version: str,
        arm: str | None,
        answer_model: str | None,
        memory_used: bool,
    ) -> None:
        """Maybe queue this finished request for the judge. Never raises, never waits."""
        try:
            rate = self._settings.AI_JUDGE_SAMPLE_RATE
            if rate <= 0:
                return
            why = skip_reason(
                route=route,
                guard=state.get("guard"),
                llm_used=bool(state.get("llm_used")),
                memory_used=memory_used,
                has_answer=bool(state.get("answer")),
            )
            if why is not None:
                JUDGE_SAMPLES.labels(outcome="ineligible").inc()
                return
            if self._rng() >= rate:
                return
            built = build_sample(
                state=state,
                settings=self._settings,
                route=route,
                request_id=request_id,
                prompt_version=prompt_version,
                arm=arm,
                answer_model=answer_model,
                memory_used=memory_used,
            )
            if isinstance(built, Skip):
                JUDGE_SAMPLES.labels(outcome="ineligible").inc()
                logger.debug("judge sample skipped request_id=%s reason=%s", request_id, built.value)
                return
            task = asyncio.get_running_loop().create_task(self._push(built))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        except Exception:  # noqa: BLE001 - sampling must never reach the request
            JUDGE_SAMPLES.labels(outcome="error").inc()
            logger.exception("judge sampling failed request_id=%s", request_id)

    async def _push(self, sample: OnlineSample) -> None:
        try:
            result = await asyncio.wait_for(self._queue.put(sample.to_json()), self._timeout)
        except Exception:  # noqa: BLE001 - includes the timeout
            result = "error"
            logger.warning("judge sample not queued (timeout or error) request_id=%s", sample.request_id)
        JUDGE_SAMPLES.labels(outcome={"enqueued": "enqueued", "full": "dropped_full"}.get(result, "error")).inc()

    async def drain(self) -> None:
        """Wait for queued pushes. For tests and shutdown; a request never calls it."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
