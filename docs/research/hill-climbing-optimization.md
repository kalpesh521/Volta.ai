# Hill climbing in Volta.ai: where to use it, and is it production practice?

Research date: 2026-12-26. Code read-only survey of `backend/`, `simulator/`.

## Answer up front

Yes, hill climbing is mainstream in December 2026, but in two different forms. **(1) The eval-driven "hill-climb loop" for AI apps** (change one thing, score it on an eval set, keep it only if the score rises, check a held-out split) is now standard engineering practice, and automatic prompt optimizers built on it (GEPA via DSPy / MLflow) have named production users. **(2) Classic local search** (hill climbing, simulated annealing) for energy scheduling is mostly research; production home-energy optimizers use exact methods (LP/MILP/DP), which Volta's optimizer already does. Volta is unusually well placed: it already has deterministic eval harnesses, a capped LLM-judge runner, a canary + promote/hold/rollback comparison, a cache-threshold sweep and a ground-truth-labelled simulator. The best first move is a **zero-LLM-cost loop**: tune RAG retrieval parameters against a labelled question-to-passage set (recall@5). Then alert thresholds against simulator labels. Spend LLM credits on prompt optimization last, under the existing call cap.

## What "hill climbing" means in 2026

| Sense | Loop | Typical tools |
|---|---|---|
| (a) Classic local search | Start from a solution, try a neighbour move, keep it if the objective improves; restarts or annealing escape local optima | Hand-rolled, Optuna (TPE), simulated annealing |
| (b) AI-app hill climbing | Fixed eval set (train / held-out), one change per round (prompt, model, retrieval knob, agent step), keep if held-out score rises, else revert | Eval harness + LLM judge; GEPA / DSPy, MLflow `optimize_prompts`; canary A/B; bandits for online |

## Is it used in production (Dec 2026)? Evidence

| Technique | Who / where | Maturity | Source |
|---|---|---|---|
| Eval-driven hill-climb loop (one change, keep if score up, held-out split, noise check, judge different from tested model) | Anthropic engineering guidance (Jan 2026) and its "build-eval / hillclimb" workflow (Sep 2026); Cline guide; Arize | Mainstream practice | [anthropic.com](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents), [arize.com](https://arize.com/blog/claude-hillclimb-production-traces/), [cline.bot](https://cline.bot/blog/a-practical-guide-to-hill-climbing) |
| Evaluation-driven development, CI gates on prompt changes, production failures become test cases | Google web.dev guidance, O'Reilly | Mainstream practice | [web.dev](https://web.dev/learn/ai/evaluation-driven-development), [oreilly.com](https://www.oreilly.com/radar/escaping-poc-purgatory-evaluation-driven-development-for-ai-systems) |
| "Generic improved prompt" can lower pass rates: every change must be measured | Jan 2026 paper | Research (supports practice) | [arXiv 2601.22025](https://arxiv.org/abs/2601.22025) |
| GEPA reflective prompt optimizer (ICLR 2026 oral) | Self-reported 50+ production uses; named: Nubank support agents, Databricks Genie table search, Microsoft AI judge prompt; integrated in DSPy, MLflow, Opik, Pydantic AI, Google ADK | Early production | [GEPA README](https://github.com/gepa-ai/gepa), [arXiv 2507.19457](https://arxiv.org/abs/2507.19457) |
| GEPA on a production classifier | Decagon (Mar 2026): ~20 training examples beat 500; frontier reflection model needed (+5-6%), length cap curbs overfitting | Production case study | [decagon.ai](https://decagon.ai/blog/optimizing-gepa-for-production) |
| MLflow `mlflow.genai.optimize_prompts()` (GEPA, metaprompting) | Databricks / MLflow | Beta | [mlflow.org](https://mlflow.org/docs/latest/genai/prompt-registry/optimize-prompts/) |
| Agent Lightning, TextGrad, "self-improving agents" | Microsoft Research; Thoughtworks Radar (Apr 2026) | Research / early adopters; no verified production numbers found | [microsoft.com](https://www.microsoft.com/en-us/research/project/agent-lightning/), [thoughtworks.com](https://www.thoughtworks.com/radar/languages-and-frameworks/agent-lightning) |
| Learned / quality-constrained model routing | RouteLLM (>2x cost cut on benchmarks); an EMNLP 2025 industry paper reports a deployed router with ~44% cost cut at quality parity (from search summary; I could not open the PDF text to confirm) | Early production | [arXiv 2406.18665](https://arxiv.org/html/2406.18665v4), [ACL 2025 industry](https://aclanthology.org/2025.emnlp-industry.170.pdf) |
| Bandits (Thompson sampling) for messages / recommendations | LinkedIn email marketing (BanditLP, Jan 2026); Meta Reels cold start (epinet) | Production at large scale | [arXiv 2601.15552](https://arxiv.org/abs/2601.15552), [arXiv 2412.04484](https://arxiv.org/html/2412.04484v1) |
| Home battery / tariff optimization | Kraken (Octopus) residential flex, 270k+ devices (algorithm not disclosed); E.ON Next Optimise; EMHASS (open source, LP/MILP with HiGHS) | Production (exact optimizers, not local search) | [kraken.tech](https://www.kraken.tech/case-studies/octopus-energy-residential-flexibility), [emhass docs](https://emhass.readthedocs.io/en/stable/lpems.html) |
| Simulated annealing / iterated local search for appliance + PV + battery scheduling | Academic papers | Research | [arXiv 2606.13407](https://arxiv.org/html/2606.13407), [Optim. Letters 2021](https://doi.org/10.1007/S11590-020-01545-8) |
| TPE (Optuna) for tuning thresholds on backtests, with a once-only hold-out window | Widely used tool; finance papers stress hold-out and stability terms | Production tool, method well known | [arXiv 2304.11127](https://arxiv.org/abs/2304.11127) |

Takeaway: use exact solvers where they exist (Volta already does), and use hill climbing for **knobs, thresholds, prompts and routing**, scored offline first.

## What Volta already has (the loop's building blocks)

| Building block | Path | Why it matters |
|---|---|---|
| Deterministic trajectory eval (250 turns, zero model calls, CI exit code) | `backend/app/agents_platform/evals/runner.py`, `evals/trajectories.jsonl` | Regression gate for every kept change |
| Capped LLM judge (`ModelCallBudget`, stops on errors) + deterministic checks + pairwise + calibration (Cohen's kappa) | `evals/judge/` (`runner.py`, `calibration.py`, 41 cases, 12 calibration labels) | Scorer for prompt changes; doc 05 asks kappa >= 0.7 on 100 labels before it gates |
| Canary arm assignment + promote/hold/rollback recommender (human promotes) | `agents_platform/registry/canary.py`, `agents_platform/online/comparison.py`, `online/sampler.py` | Online A/B half of the loop, already human-approved |
| Routing replay (cost shape per tier, zero calls) | `evals/routing_replay.py`, `agents_platform/model_routing.py`, `app/ai/llm/routing.py` | Cost side of a routing hill climb for free |
| Semantic cache threshold sweep (precision / recall, fails on any false hit) | `agents_platform/cache/evaluate.py`, `cache/eval_pairs.json` | A finished hill-climb template to copy |
| Classifier / rules / red-team evals | `evals/classifier/`, `evals/rules/`, `evals/redteam/` | Safety regression sets |
| Simulator with season-weighted scenarios and a ground-truth scenario label on every tick | `simulator/scenarios.py`, `simulator/engines/` | Offline environment for alerts, forecast, optimizer |
| User "acted" signal (device confirmed / rule approved), answer thumbs | `agents_platform/ambient/acted.py`, `api/feedback.py` | Online reward for recommender / prompts |

## Opportunities, ranked by value / effort

| # | Area & paths | Objective (score) | What gets tweaked | Loop | Guardrails | Expected gain | Effort |
|---|---|---|---|---|---|---|---|
| 1 | **RAG retrieval** `app/modules/knowledge/retrieval.py`, `app/ai/config.py` (`RAG_TOP_K=5`, `RAG_MIN_SCORE=0.08`, `RAG_CHUNK_CHARS=900`, `RAG_CHUNK_OVERLAP=120`), hard-coded 0.75/0.25 vector/lexical mix, MMR `diversity=0.7` | recall@5 and MRR on a labelled question-to-passage set; secondary: passages per answer (prompt tokens) | Those 6 knobs | Offline coordinate hill climb + random restarts (or Optuna TPE); no retrieval eval exists today | Zero chat calls (local hashing embedder; chunk-size trials need re-embedding, embedding calls only); held-out split | Fewer "I don't know" / ungrounded answers, fewer prompt tokens | S-M |
| 2 | **Alert thresholds** `app/modules/assistant/domain/alerts.py` (`STALE_AFTER_SECONDS`, `HIGH_IMPORT_FRACTION=0.8`, sustain/cooldown seconds, voltage/frequency margins, `LOW_BATTERY_MARGIN_PERCENT`), `freshness.py` | Precision and time-to-detect against simulator scenario labels (outage, high import, offline inverter), alerts per home per week | Threshold constants | Offline: replay labelled simulator days through the alert engine, hill climb per alert family | **Hard constraint: recall of safety-critical alerts (low battery in outage, grid outage) must stay 100 %**; reject any candidate that misses one; person reviews the diff | Less alert fatigue, faster detection | M |
| 3 | **Forecast calibration** `agents_platform/agents/forecast/calibration.py`, `engine.py` | Pinball loss / interval coverage (e.g. P10-P90 covers ~80 %) on simulator + recorded telemetry, rolling-origin backtest | High quantile used, `MIN_SAMPLES`, clamp [0.6, 1.1], sun-elevation guard | Offline backtest, hill climb, one hold-out month untouched | Zero LLM; keep clamps as hard bounds | Better plans downstream (optimizer uses the forecast as certain) | S-M |
| 4 | **Multi-appliance placement** `agents_platform/agents/optimizer/appliances.py` (coordinate descent, already a hill climb), `models.py` (`min_shift_saving_inr=0.5`, `max_descent_rounds=4`) | Optimality gap vs brute force on small instances (2-3 appliances, enumerable); INR saved vs baseline on synthetic homes (`evals/synthetic_home.py`) | Add random-restart orders, pairwise swap moves or short simulated annealing on start times; tune the two knobs | Offline benchmark; keep `verify.py` and the "never worse than baseline" net | **Do not touch the battery DP** (`convex_dp.py` is exact). Plan stays advice; every device action still needs user confirmation. Keep determinism (seeded) | Small INR gains only when 2+ appliances interact; mostly correctness insurance | M |
| 5 | **Recommender** `agents_platform/ambient/recommender/engine.py` (`Thresholds`, rank order), `acting.py` | Acted-rate (user confirmed device action or approved rule) per shown recommendation; dismissal rate | Candidate thresholds, kind ordering; later a Thompson-sampling bandit over kinds per home segment | Phase 1 offline replay of logged runs; phase 2 online bandit once traffic exists | "Acted" only from user actions (already enforced); cap of 3 items stays; never auto-execute; optimizer kinds still tier-gated | Higher usefulness of the daily tips | M-L (needs traffic) |
| 6 | **Model routing** `agents_platform/model_routing.py`, `app/ai/llm/routing.py`, `AI_ROUTING_TIERS` | Cost per answer (routing replay, free) subject to judge score >= control on a small slice | Tier rules, budget-fraction cutoffs, which roles go to the cheaper model | Offline cost replay first; quality check on a tiny capped judge run; then canary | Trajectories must not change (replay already checks); budget cap; human promotes | 20-40 % LLM cost, if quality holds (literature range, not measured here) | S (cost side), M (quality) |
| 7 | **Answer / agent prompts** `app/modules/assistant/prompts.py` (`PROMPT_VERSION`), `agents/automation_rule/prompt.py`, `registry/prompts.py` | Judge rubric mean + deterministic checks (`judge/deterministic.py`) on held-out cases; then canary via `online/comparison.py` | Prompt text (manual one-change-per-round first; GEPA-style later) | Offline, **hard call cap per run** via `ModelCallBudget`; canary online with human promotion | First grow calibration to ~100 labels and reach kappa >= 0.7; judge model differs from answer model; length cap on prompts | Better grounded answers; highest LLM cost of all items | M |
| 8 | **Intent classifier / input guard rules** `evals/classifier/`, `evals/rules/`, `agents_platform/guardrails/` | Accuracy on classifier cases (25) and rules cases (28); red-team pass rate must not drop | Rule keywords, thresholds | Offline, deterministic paths free | Red-team suite is a hard gate | Fewer misroutes | S |
| 9 | **Semantic cache threshold** `agents_platform/cache/evaluate.py` | Hit recall with zero false hits | Threshold | Already a sweep; extend `eval_pairs.json` with real-traffic pairs | Existing exit-1 on any false hit | More cache hits = fewer LLM calls | S |

Not worth hill climbing: connector normalizer (`app/connectors/normalizer.py`, adapters) and the battery DP. Both are correctness code: use tests, not score-chasing.

## Recommended first step: retrieval hill climb (zero chat-model calls)

1. **Eval set**: 40-60 real owner-style questions over the knowledge base, each labelled with the passage(s) that answer it, stored as `backend/app/modules/knowledge/eval/retrieval_cases.jsonl`. Split 70/30 train / held-out, fixed seed.
2. **Harness**: `backend/app/modules/knowledge/evaluate.py`, modelled on `agents_platform/cache/evaluate.py` (same CLI shape: `--json`, `--embedder local|configured`, exit code). It calls the real `retrieval.py` with parameters passed in, and reports recall@5, MRR, mean passages returned.
3. **Search**: coordinate hill climb over `RAG_TOP_K`, `RAG_MIN_SCORE`, vector/lexical weight, MMR diversity (make the last two settings first, defaults unchanged); 3 random restarts. Chunk size/overlap only in a second pass, since each value needs re-embedding.
4. **Keep rule**: accept a change only if held-out recall@5 rises by more than the noise band (measure noise from two seeds first) and passages per answer does not grow by more than 1.
5. **Ship**: a person changes `.env` defaults; the trajectory eval stays green.

Cost: zero chat-model calls; zero network with the local embedder. Metric to report: held-out recall@5 before / after.

## Risks

| Risk | Mitigation |
|---|---|
| Overfitting to the eval set (Decagon saw 500 examples do worse than 20) | Fixed held-out split touched only at accept time; refresh the set from production failures; one change per round |
| LLM cost (owner caps real calls at 2-3 per test session) | Items 1-6, 8, 9 are zero or near-zero chat calls; prompt optimization (7) only with `ModelCallBudget`, cheap answer model, and after judge calibration |
| Reward hacking: judge-pleasing verbose answers, alerts suppressed to raise precision, recommendations chosen because they are easy to click | Deterministic checks alongside the judge; hard constraints (safety-alert recall 100 %, prompt length cap); judge model differs from tested model; track a counter-metric for each objective |
| Safety | Never auto-switch critical appliances; device actions keep user confirmation; promotions stay human (canary and `comparison.py` only recommend); optimizer keeps `verify.py` and the baseline net |
| Noise mistaken for gains | Measure run-to-run variance before the first round; require the gain to exceed it |
| Stale gains (tariffs, seasons, new models change) | Re-run the loops quarterly and on model or tariff changes; keep reports in `var/` for comparison |
