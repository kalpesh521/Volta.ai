"""Command line for the real-model preflight. See the package docstring for the options."""
from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable, Sequence

from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.preflight import probes as probe_module
from app.agents_platform.preflight.checks import Check, Probes, Status, exit_code, run_checks
from app.agents_platform.preflight.ping import ping_model
from app.agents_platform.preflight.render import render_json, render_text
from app.ai.config import AISettings, get_ai_settings
from app.core.config import settings as core_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.agents_platform.preflight", description="Is the complete workflow ready to run on a real model?")
    parser.add_argument("--offline", action="store_true", help="check configuration only; touch no network")
    parser.add_argument("--json", action="store_true", help="print JSON instead of the checklist")
    parser.add_argument("--ping", action="store_true", help="also make ONE tiny real model call (needs --max-calls 1)")
    parser.add_argument("--max-calls", type=int, default=None, help="the model-call cap; --ping accepts exactly 1")
    parser.add_argument("--timeout", type=float, default=3.0, help="seconds each reachability probe may take (default 3)")
    return parser


def validate(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """The ping is the only thing here that can spend money, so it is refused unless the cap is stated and is exactly 1."""
    if args.max_calls is not None and not args.ping:
        parser.error("--max-calls only applies together with --ping")
    if args.ping and args.max_calls != 1:
        parser.error("--ping makes exactly one model call and refuses to run without an explicit --max-calls 1")


async def run(
    args: argparse.Namespace,
    *,
    ai: AISettings | None = None,
    core=None,
    run_probes: Callable[..., Awaitable[Probes]] = probe_module.probe_all,
    alembic_head: Callable[[], str | None] = probe_module.alembic_head,
    tariffs: Callable[[], list] = probe_module.tariff_infos,
    ping: Callable[..., Awaitable[Check]] = ping_model,
) -> tuple[list[Check], int]:
    """Run the checklist (and the ping if asked). Returns the checks and the number of model calls made."""
    ai = ai or get_ai_settings()
    core = core or core_settings
    probes = Probes() if args.offline else await run_probes(ai, core, timeout=args.timeout)
    checks = run_checks(ai, core, probes, alembic_head=alembic_head(), tariffs=tariffs())
    budget = ModelCallBudget(1 if args.ping else 0)
    if args.ping:
        model_checks = [c for c in checks if c.id in {"llm.answer"}]
        if any(c.status is Status.FAIL for c in model_checks):
            checks.append(Check("ping", "Real-model ping", Status.FAIL, "skipped: the answer model is not usable (see above); no call was made", "fix the answer model first"))
        else:
            checks.append(await ping(ai, budget))
    return checks, budget.used


def main(argv: Sequence[str] | None = None, **overrides) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    validate(args, parser)
    checks, calls = asyncio.run(run(args, **overrides))
    print((render_json if args.json else render_text)(checks, calls_spent=calls))
    return exit_code(checks)


if __name__ == "__main__":
    sys.exit(main())
