"""
The offline model-routing replay (doc 20 §6): the trajectory dataset through the real graph and the real router, zero calls.

The full-dataset numbers are pinned: a change to the policy, the hint or the planner that moves calls between tiers
fails here and has to be looked at (and doc 20's table updated), exactly like a trajectory change.
"""
from __future__ import annotations

import json

import pytest

from app.agents_platform.evals.cases import DEFAULT_TRAJECTORIES_PATH, load_trajectories
from app.agents_platform.evals.routing_replay import (
    PLACEHOLDER_TIERS,
    main,
    replay,
    replay_settings,
    summarize,
)
from app.agents_platform.model_routing import build_router


async def run(plan: str, *, cases=None, budget_fraction=None, prices: str = "", tiers: str = PLACEHOLDER_TIERS):
    settings = replay_settings(tiers=tiers, prices=prices)
    router = build_router(settings)
    cases = cases if cases is not None else load_trajectories()
    results, log = await replay(cases, router=router, settings=settings, plan=plan, budget_fraction=budget_fraction)
    return summarize(results, log, plan=plan, budget_fraction=budget_fraction, prices=dict(router.prices))


async def test_the_whole_dataset_replays_unchanged_with_the_pinned_tier_shape_for_plus():
    report = await run("plus")
    assert (report.cases, report.cases_passed) == (250, 250), "routing must never change a trajectory"
    # Same call count as the trajectory eval itself (29 router + 205 answer + 5 guard).
    assert report.calls == 239 and report.failed_calls == 1  # the dataset's "guard model unavailable" case
    assert report.by_tier == {"failed": 1, "fast": 33, "standard": 100, "strong": 105}
    assert report.by_role_tier == {
        "answer/standard": 100, "answer/strong": 105, "guard/failed": 1, "guard/fast": 4, "router/fast": 29,
    }
    assert report.by_reason == {
        "classification": 33, "failed": 1, "multi_agent": 32, "planning": 73, "planning+plan_cap": 4, "simple": 96,
    }
    assert report.estimated_usd is None and report.unpriced_models == ["replay-fast", "replay-standard", "replay-strong"]


SUBSET = ("single-battery-discharging", "multi-fault-code-and-battery", "plan-forecast-solar")


@pytest.fixture(scope="module")
def subset():
    by_id = {c.id: c for c in load_trajectories()}
    picked = [by_id[i] for i in SUBSET if i in by_id]
    assert len(picked) == 3, f"subset ids changed: {sorted(set(SUBSET) - set(by_id))}"
    return picked


async def test_a_free_plan_is_capped_at_standard(subset):
    free = await run("free", cases=subset)
    plus = await run("plus", cases=subset)
    assert free.cases_passed == plus.cases_passed == 3
    assert free.by_tier == {"standard": 3} and "strong" not in free.by_tier
    assert plus.by_tier == {"standard": 1, "strong": 2}


async def test_a_nearly_spent_budget_moves_every_call_to_fast(subset):
    low = await run("plus", cases=subset, budget_fraction=0.05)
    assert low.cases_passed == 3 and low.by_tier == {"fast": 3}
    assert all(reason.endswith("+low_budget") for reason in low.by_reason)


async def test_prices_give_an_estimate_only_when_every_serving_model_is_priced(subset):
    prices = {m: {"input": 1.0, "output": 2.0} for m in ("replay-standard", "replay-strong")}
    priced = await run("plus", cases=subset, prices=json.dumps(prices))
    # 3 calls at (1.0 * 1200 + 2.0 * 300) / 1e6 USD each
    assert priced.estimated_usd == pytest.approx(3 * 0.0018) and priced.unpriced_models == []
    partly = await run("plus", cases=subset, prices=json.dumps({"replay-strong": {"input": 1.0, "output": 2.0}}))
    assert partly.estimated_usd is None and partly.unpriced_models == ["replay-standard"]


def test_the_cli_prints_the_shape_and_exits_zero(subset, tmp_path, capsys):
    cases = tmp_path / "cases.jsonl"
    lines = [line for line in DEFAULT_TRAJECTORIES_PATH.read_text(encoding="utf-8").splitlines() if json.loads(line)["id"] in SUBSET]
    cases.write_text("\n".join(lines), encoding="utf-8")
    assert main(["--cases", str(cases), "--plan", "plus", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report[0]["plan"] == "plus" and report[0]["by_tier"] == {"standard": 1, "strong": 2}


def test_the_cli_refuses_an_empty_table_from_the_environment(monkeypatch):
    monkeypatch.setenv("AI_ROUTING_TIERS", "")
    from app.ai.config import get_ai_settings

    get_ai_settings.cache_clear()
    try:
        with pytest.raises(SystemExit, match="AI_ROUTING_TIERS is empty"):
            main(["--use-env", "--plan", "plus"])
    finally:
        get_ai_settings.cache_clear()
