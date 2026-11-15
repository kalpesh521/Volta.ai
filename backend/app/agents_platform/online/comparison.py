"""
Canary comparison: from sampled judge scores, recommend promote, hold or rollback (tracker 5.4b).

    python -m app.agents_platform.online.comparison --samples var/judge_samples.jsonl

**It only recommends.** Nothing here writes a setting, a flag or the registry; promoting a prompt is an environment change
made by a person (`AI_PROMPT_ANSWER_VERSION=...`), and a rollback is clearing `AI_CANARY_*`.

The rule is deliberately simple, with no statistics library, and every number in it is a setting:

1. **Enough data.** Fewer than `min_samples` scored answers in either arm is `hold` ("not enough judged answers"): nothing
   else is looked at, because an interval from a handful of scores means nothing.
2. For each criterion and for the per-answer mean of all of them, take the difference `delta = canary - control` of the arm
   means (1 to 5 scale) and its standard error `se = sqrt(var_c / n_c + var_t / n_t)`, then the interval
   `delta +/- z * se` (a normal approximation, adequate from about 30 per arm; `z = 1.96` is about 95 %).
3. **Rollback** if the canary's hard-failure rate (the deterministic checks: ungrounded number, action claim, unsafe advice,
   empty field) is more than `HARD_FAILURE_MARGIN` above the control's, or if any criterion (or the overall mean) is
   significantly worse by a meaningful amount: the interval's upper end is below 0 *and* `delta <= -min_effect`.
4. **Promote** only if the overall mean is significantly better by a meaningful amount (interval's lower end above 0 *and*
   `delta >= min_effect`), no criterion tripped rule 3, and the canary's hard-failure rate is no higher than the control's.
5. Otherwise **hold**.

Known weaknesses, on purpose and written down: seven comparisons at 95 % each mean that, with no real difference, one of them
flags roughly one time in four (so a rollback recommendation deserves a look, and costs little when wrong); the scores come from a
judge that is not calibrated against humans yet (tracker 3.5, Y8), so a *level* means little and a *difference between arms* is the
only thing used; and only the arm label separates the groups, so traffic that is not comparable between arms (different users,
a different mix of questions) is not corrected for. Raise `min_samples` before acting on a close call.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path
from statistics import fmean, variance
from typing import Any

from app.agents_platform.evals.judge.rubric import CRITERIA
from app.ai.config import get_ai_settings

HARD_FAILURE_MARGIN = 0.02  # two percentage points


class Recommendation(StrEnum):
    PROMOTE = "promote"
    HOLD = "hold"
    ROLLBACK = "rollback"


@dataclass(frozen=True)
class Delta:
    """The canary's mean minus the control's, with its interval."""

    name: str
    control_mean: float
    canary_mean: float
    delta: float
    low: float
    high: float

    def significantly_worse(self, min_effect: float) -> bool:
        return self.high < 0 and self.delta <= -min_effect

    def significantly_better(self, min_effect: float) -> bool:
        return self.low > 0 and self.delta >= min_effect


@dataclass
class Verdict:
    recommendation: Recommendation
    reasons: list[str]
    n_control: int
    n_canary: int
    overall: Delta | None = None
    criteria: list[Delta] = field(default_factory=list)
    hard_failure_rate_control: float = 0.0
    hard_failure_rate_canary: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["recommendation"] = self.recommendation.value
        return out


@dataclass(frozen=True)
class Scored:
    """One scored answer: its arm, its criterion scores and whether it failed a hard check."""

    arm: str
    scores: dict[str, int]
    hard_failed: bool

    @property
    def overall(self) -> float:
        return fmean(self.scores[c.value] for c in CRITERIA)


def read_samples(lines: Iterable[str]) -> list[Scored]:
    """The scored answers in a sampler JSONL file. Lines that are not valid, or were not scored, are ignored."""
    scored: list[Scored] = []
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(record, dict):
            continue
        scores = record.get("scores")
        if record.get("outcome") != "scored" or not isinstance(scores, dict):
            continue
        if record.get("arm") not in ("control", "canary") or not all(c.value in scores for c in CRITERIA):
            continue
        scored.append(Scored(record["arm"], {c.value: int(scores[c.value]) for c in CRITERIA}, bool(record.get("hard_failures"))))
    return scored


def _delta(name: str, control: Sequence[float], canary: Sequence[float], z: float) -> Delta:
    mc, mt = fmean(control), fmean(canary)
    se = math.sqrt(variance(control) / len(control) + variance(canary) / len(canary))
    delta = mt - mc
    return Delta(name, round(mc, 3), round(mt, 3), round(delta, 3), round(delta - z * se, 3), round(delta + z * se, 3))


def compare(
    samples: Iterable[Scored], *, min_samples: int = 30, z: float = 1.96, min_effect: float = 0.1
) -> Verdict:
    """The recommendation for these scored answers. See the module docstring for the rule."""
    control = [s for s in samples if s.arm == "control"]
    canary = [s for s in samples if s.arm == "canary"]
    verdict = Verdict(Recommendation.HOLD, [], len(control), len(canary))
    if min(len(control), len(canary)) < min_samples:
        verdict.reasons.append(
            f"not enough judged answers: {len(control)} control and {len(canary)} canary, at least {min_samples} of each are needed"
        )
        return verdict

    verdict.hard_failure_rate_control = round(sum(s.hard_failed for s in control) / len(control), 4)
    verdict.hard_failure_rate_canary = round(sum(s.hard_failed for s in canary) / len(canary), 4)
    verdict.overall = _delta("overall", [s.overall for s in control], [s.overall for s in canary], z)
    verdict.criteria = [
        _delta(c.value, [s.scores[c.value] for s in control], [s.scores[c.value] for s in canary], z) for c in CRITERIA
    ]

    worse = [d for d in (verdict.overall, *verdict.criteria) if d.significantly_worse(min_effect)]
    hard_worse = verdict.hard_failure_rate_canary > verdict.hard_failure_rate_control + HARD_FAILURE_MARGIN
    if hard_worse:
        verdict.reasons.append(
            f"hard-failure rate {verdict.hard_failure_rate_canary:.1%} (canary) vs {verdict.hard_failure_rate_control:.1%} (control)"
        )
    verdict.reasons.extend(f"{d.name} is worse by {-d.delta:.2f} (interval {d.low:.2f} to {d.high:.2f})" for d in worse)
    if hard_worse or worse:
        verdict.recommendation = Recommendation.ROLLBACK
        return verdict

    no_new_failures = verdict.hard_failure_rate_canary <= verdict.hard_failure_rate_control
    if verdict.overall.significantly_better(min_effect) and no_new_failures:
        verdict.recommendation = Recommendation.PROMOTE
        verdict.reasons.append(
            f"overall is better by {verdict.overall.delta:.2f} (interval {verdict.overall.low:.2f} to {verdict.overall.high:.2f}) "
            "with no criterion worse and no new hard failures"
        )
        return verdict

    verdict.reasons.append("no difference that is both significant and large enough to act on")
    return verdict


def main(argv: Sequence[str] | None = None) -> int:
    settings = get_ai_settings()
    parser = argparse.ArgumentParser(prog="python -m app.agents_platform.online.comparison", description=__doc__.split("\n\n")[0])
    parser.add_argument("--samples", type=Path, default=Path(settings.AI_JUDGE_SAMPLE_LOG_PATH))
    parser.add_argument("--min-samples", type=int, default=settings.AI_CANARY_MIN_SAMPLES)
    parser.add_argument("--z", type=float, default=settings.AI_CANARY_Z)
    parser.add_argument("--min-effect", type=float, default=settings.AI_CANARY_MIN_EFFECT)
    parser.add_argument("--json", action="store_true", help="print the verdict as JSON")
    args = parser.parse_args(argv)
    try:
        samples = read_samples(args.samples.read_text(encoding="utf-8").splitlines())
    except OSError as exc:
        print(f"cannot read {args.samples}: {exc}", file=sys.stderr)
        return 2
    verdict = compare(samples, min_samples=args.min_samples, z=args.z, min_effect=args.min_effect)
    if args.json:
        print(json.dumps(verdict.to_dict(), indent=2))
    else:
        print(f"{verdict.recommendation.value.upper()}  ({verdict.n_control} control, {verdict.n_canary} canary scored answers)")
        for reason in verdict.reasons:
            print(f"  - {reason}")
        if verdict.overall:
            for d in (verdict.overall, *verdict.criteria):
                print(f"    {d.name:<17} control {d.control_mean:<6} canary {d.canary_mean:<6} delta {d.delta:+.3f}  [{d.low:+.3f}, {d.high:+.3f}]")
        print("This is a recommendation only. Nothing was changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
