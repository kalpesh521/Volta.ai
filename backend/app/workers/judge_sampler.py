"""
Online judge worker (tracker 5.4a): scores a sample of real answers with the L3 judge and records the scores.

    python -m app.workers.judge_sampler                      # run until SIGTERM
    python -m app.workers.judge_sampler --once               # score what is queued now, then exit
    python -m app.workers.judge_sampler --allow-same-model   # judge with the answer model (optimistic scores)

**Off unless you turn it on, twice.** The API queues samples only when `AI_JUDGE_SAMPLE_RATE` is above 0, and this process
only exists under the compose profile `judge`. Nothing in the repository starts it.

**It spends real money**, so it refuses to start unless a judge model is configured (`AI_JUDGE_LLM_MODEL`, not the answer model
unless you pass `--allow-same-model`) and the platform store is Redis (the API and this process must share the queue). Every
call is under two hard caps, `AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY` (kept in Redis, survives restarts) and
`AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN`; samples beyond them are counted as skipped by the cap and dropped. Three model errors in a row
stop the worker with exit status 1. The daily cap is one atomic counter in Redis, so replicas cannot overshoot it together;
the per-run cap is per process, so run ONE replica unless you want the per-run cap multiplied by the number of replicas.

Scores go to Prometheus (`volta_judge_*`, on `WORKER_METRICS_PORT`) and to `AI_JUDGE_SAMPLE_LOG_PATH` as JSON lines.
`python -m app.agents_platform.online.comparison` reads that file to compare a canary prompt with the control.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import signal
from collections.abc import Callable

from app.agents_platform.budgets.store import BudgetStore, RedisBudgetStore
from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.evals.judge.__main__ import JudgeSetupError, check_judge_setup, eval_settings
from app.agents_platform.infra.redis import get_redis_provider
from app.agents_platform.online.queue import RedisSampleQueue, SampleQueue
from app.agents_platform.online.sample import OnlineSample
from app.agents_platform.online.scoring import CallCap, JsonlSink, OnlineJudge
from app.ai.config import AISettings, get_ai_settings
from app.ai.llm.factory import ChatModelFactory
from app.ai.llm.gateway import LangChainStructuredLLM
from app.core.config import settings as core_settings
from app.core.logging_config import configure_logging
from app.core.metrics import JUDGE_QUEUE_DEPTH, JUDGE_SAMPLES, start_worker_metrics_server
from app.core.telemetry import configure_telemetry, shutdown_telemetry

logger = logging.getLogger("volta.judge.worker")


async def run(
    queue: SampleQueue,
    judge: OnlineJudge,
    stop: asyncio.Event,
    *,
    poll_seconds: float,
    once: bool = False,
    on_idle: Callable[[], None] | None = None,
) -> int:
    """Score queued samples until `stop`, the queue is empty (`once`), or the judge hits its error streak. Exit status."""
    while not stop.is_set():
        depth = await queue.depth()
        if depth is not None:
            JUDGE_QUEUE_DEPTH.set(depth)
        payload = await queue.get()
        if payload is None:
            if once:
                return 0
            if on_idle:
                on_idle()
            try:
                await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                pass
            continue
        try:
            sample = OnlineSample.from_json(payload)
        except ValueError:
            JUDGE_SAMPLES.labels(outcome="invalid").inc()
            logger.warning("dropped a queue item that is not a judge sample")
            continue
        await judge.score(sample)
        if judge.should_stop:
            logger.error("stopping: the judge model failed %d times in a row; check AI_JUDGE_LLM_* and the key", judge.consecutive_errors)
            return 1
    return 0


def build(config: AISettings, *, allow_same_model: bool) -> tuple[SampleQueue, OnlineJudge]:
    """Everything the worker needs, or `JudgeSetupError` saying what to set. Sends nothing."""
    if config.AI_PLATFORM_STORE != "redis":
        raise JudgeSetupError(
            "set AI_PLATFORM_STORE=redis: the API and this worker must share the sample queue and the daily call cap"
        )
    _, judge_model = check_judge_setup(config, allow_same_model=allow_same_model)
    provider = get_redis_provider()
    store: BudgetStore = RedisBudgetStore(provider)
    cap = CallCap(
        ModelCallBudget(config.AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN), store, config.AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY
    )
    llm = LangChainStructuredLLM(ChatModelFactory(eval_settings(config)))  # retries and fallback off: one call is one request
    judge = OnlineJudge(llm, cap, config, JsonlSink(config.AI_JUDGE_SAMPLE_LOG_PATH), judge_model=judge_model)
    return RedisSampleQueue(provider, config.AI_JUDGE_SAMPLE_QUEUE_MAX), judge


async def _main(once: bool, allow_same_model: bool) -> int:
    config = get_ai_settings()
    try:
        queue, judge = build(config, allow_same_model=allow_same_model)
    except JudgeSetupError as exc:
        logger.error("not starting: %s", exc)
        return 2
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    logger.info(
        "judge sampler started (daily cap %d, per-run cap %d, log %s)",
        config.AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY, config.AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN, config.AI_JUDGE_SAMPLE_LOG_PATH,
    )
    status = await run(queue, judge, stop, poll_seconds=config.AI_JUDGE_SAMPLE_POLL_SECONDS, once=once)
    logger.info("judge sampler stopped with status %d", status)
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.workers.judge_sampler", description=__doc__.split("\n\n")[0])
    parser.add_argument("--once", action="store_true", help="score what is queued now, then exit")
    parser.add_argument("--allow-same-model", action="store_true", help="judge with the answer model (scores are optimistic)")
    args = parser.parse_args(argv)
    configure_logging(core_settings.LOG_LEVEL, json_logs=core_settings.LOG_JSON)
    configure_telemetry(core_settings, service_name="volta-judge-sampler")
    start_worker_metrics_server(core_settings.WORKER_METRICS_PORT)
    try:
        return asyncio.run(_main(args.once, args.allow_same_model))
    finally:
        shutdown_telemetry()


if __name__ == "__main__":
    raise SystemExit(main())
