"""Command line for the classifier quality run. See the package docstring."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.evals.classifier.run import DEFAULT_CASES_PATH, DatasetError, evaluate, load_cases, plan, render
from app.ai.config import LLMRole, get_ai_settings
from app.ai.llm.factory import ChatModelFactory
from app.ai.llm.gateway import LangChainStructuredLLM


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.agents_platform.evals.classifier", description=__doc__)
    parser.add_argument("--max-calls", type=int, required=True, help="hard cap on real model calls for the whole run (no default)")
    parser.add_argument("--execute", action="store_true", help="really call the model; without it nothing is sent")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH)
    parser.add_argument("--limit", type=int, help="use only the first N cases")
    parser.add_argument("--report", type=Path, help="write the JSON report here")
    args = parser.parse_args(argv)
    if args.max_calls < 0:
        parser.error("--max-calls cannot be negative")
    try:
        cases = load_cases(args.cases)
    except DatasetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.limit:
        cases = cases[: args.limit]
    print(plan(cases, args.max_calls))
    if not args.execute:
        print("DRY RUN: nothing was sent. Add --execute to spend up to the cap.")
        return 0

    settings = get_ai_settings().model_copy(update={"AI_LLM_MAX_RETRIES": 0, "AI_FALLBACK_LLM_MODEL": ""})  # one call is one request
    llm = LangChainStructuredLLM(ChatModelFactory(settings))
    if not llm.is_available(LLMRole.GUARD):
        print("error: no usable guard model (set AI_GUARD_LLM_* or the answer model and its key); nothing was sent", file=sys.stderr)
        return 2
    target = settings.target(LLMRole.GUARD)
    print(f"model: {target.provider}:{target.model}")
    report = asyncio.run(evaluate(llm, cases, ModelCallBudget(args.max_calls)))
    print(render(report))
    if args.report:
        args.report.write_text(
            json.dumps({"model": f"{target.provider}:{target.model}", "summary": report.summary(),
                        "rows": [{"id": r.case.id, "label": r.case.label, "verdict": r.verdict, "tokens": r.tokens} for r in report.rows]}, indent=2) + "\n",
            encoding="utf-8",
        )
    return 1 if report.missed_injections else 0


if __name__ == "__main__":
    raise SystemExit(main())
