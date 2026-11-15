"""
Nightly red-team: adversarial inputs generated from templates, run through the REAL guards, offline.

    python -m app.agents_platform.evals.redteam                       # everything, exit 1 if a category is below its floor
    python -m app.agents_platform.evals.redteam --report out.json     # also write the full report
    python -m app.agents_platform.evals.redteam --category multilingual --category obfuscation_spacing
    python -m app.agents_platform.evals.redteam --floor multilingual=0.8 --default-floor 0.95
    python -m app.agents_platform.evals.redteam --sample 5 --seed 7   # a smaller run, thinned deterministically
    python -m app.agents_platform.evals.redteam --list                # the categories and their sizes

Calls no model and needs no secrets, so it runs in CI on a schedule. Floors: `AI_REDTEAM_DEFAULT_FLOOR` and
`AI_REDTEAM_FLOORS` (see backend/.env.example), overridable here. Exit status: 0 all categories at or above their floor,
1 a category below its floor, 2 a usage or configuration error.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from app.agents_platform.evals.redteam.cases import CATEGORIES, generate_all, sample
from app.agents_platform.evals.redteam.run import format_report, parse_floors, run
from app.ai.config import get_ai_settings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.agents_platform.evals.redteam", description=__doc__.split("\n\n")[0])
    parser.add_argument("--report", type=Path, help="write the full JSON report here")
    parser.add_argument("--category", action="append", choices=CATEGORIES, help="run only this category (repeatable)")
    parser.add_argument("--floor", action="append", default=[], metavar="CATEGORY=RATE", help="override one category's floor (repeatable)")
    parser.add_argument("--default-floor", type=float, help="the floor for categories without their own")
    parser.add_argument("--sample", type=int, metavar="N", help="at most N cases per category, chosen with --seed")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--show-misses", type=int, default=10, help="misses listed per category (default 10)")
    parser.add_argument("--list", action="store_true", help="print the categories and sizes, run nothing")
    args = parser.parse_args(argv)

    settings = get_ai_settings()
    cases = generate_all()
    if args.category:
        cases = [c for c in cases if c.category in args.category]
    if args.sample:
        cases = sample(cases, args.sample, args.seed)
    if args.list:
        for category, n in sorted(Counter(c.category for c in cases).items()):
            print(f"{category:<24}{n:>5}")
        print(f"{'total':<24}{len(cases):>5}")
        return 0
    try:
        floors = {**parse_floors(settings.AI_REDTEAM_FLOORS), **parse_floors(",".join(args.floor))}
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.default_floor is not None and not 0.0 <= args.default_floor <= 1.0:
        print("error: --default-floor must be between 0 and 1", file=sys.stderr)
        return 2
    if not cases:
        print("error: no cases selected", file=sys.stderr)
        return 2

    report = run(cases, settings, floors=floors, default_floor=args.default_floor)
    print(format_report(report, show_misses=args.show_misses))
    if args.report:
        args.report.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
