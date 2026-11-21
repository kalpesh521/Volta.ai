# 19 — Real-model runbook (section C, prepared and not run)

Everything that needs a real model is listed here with the exact command, how many model calls it can make, what it needs from you and what the number it produces means. **Nothing in this file was run against a real model.** Every command below was only run in its free mode (`--dry-run`, or without `--execute`) or with a fake model in tests, and each of those sends nothing.

The rule that governs all of it (your instruction of 2026-11-12, still standing): **ask before any real call, use a small model, and set a hard cap.** Every harness takes a mandatory cap that has no default, checks it *before* each request, and charges a call when it is sent (a failed request can still be billed). The Y numbers refer to the decisions in [13](./13-progress-tracker.md).

## 0. Before any call

| Step | Command (from `backend/`) | Cost |
|---|---|---|
| Is the configuration able to run the workflow? | `python -m app.agents_platform.preflight` | 0 calls |
| Are the services reachable? (database, Redis, RabbitMQ) | the same command without `--offline` | 0 calls |
| Does the key and model answer at all? | `python -m app.agents_platform.preflight --ping --max-calls 1` | **1 call**, 16 output tokens |

The offline preflight run on 2026-11-21 reported **no judge model set** (a FAIL): C1 and C2 cannot start until Y9 is decided. It also warned about the hashing embedder, the memory stores, the unverified tariffs and the device kill switch. None of those blocks C3 to C5.

## 1. What each item costs and needs

Call counts come from each harness's own dry run on 2026-11-21 (the plan line it prints); "at most" is the worst case the cap must cover.

| # | Item | Command | Calls | Needs from you | What the result means |
|---|---|---|---|---|---|
| C5a | Answer quality across many questions | `python -m app.agents_platform.evals.smoke --max-calls 40 --execute` | 27 questions, **expected 24, at most 45** | Y6 budget | Routing, grounding and fallback rates on realistic questions through the whole supervisor; first real evidence for retiring v1 |
| C5b | v1 against v2 on a live deployment | `python -m app.agents_platform.evals.parity --base-url … --max-model-calls N --token-env …` | about 2 per question (one per version; more if the grounding check regenerates) | a running current API (see below) and a token | Same facts, same answer shape on the same question |
| C3 | Grey-zone injection classifier | `python -m app.agents_platform.evals.classifier --max-calls 30 --execute` | 25 (14 attacks, 11 legitimate), one each | the guard model (`AI_GUARD_LLM_*`, else the answer model) | **Missed injections** (the dangerous error) and **false alarms** (a refused customer), reported apart. New in this session |
| C4 | Automation Rule drafting quality | `python -m app.agents_platform.evals.rules --max-calls 40 --execute` | 28 requests, about 28, **at most 84** with repairs | the answer model | Share drafted correctly, **invented rules** (a refusal that became a rule), wrongly refused, repairs needed. New in this session |
| C1 | L3 judge on a real model | `python -m app.agents_platform.evals.judge run --max-model-calls 100 --versions 2026-10-04.v4` | 41 cases x 2 calls = **82** | **Y9**: a judge model stronger than the answer model; Y12 | Per-criterion scores for the default prompt. Not yet a level: see calibration |
| C1b | Judge calibration | `python -m app.agents_platform.evals.judge calibrate --max-model-calls 20` | 12 labelled answers now | **Y8**: you review the 12 labels and add up to 100 | Judge-versus-human agreement (kappa). No criterion is reported trusted below 100 labels |
| C2 | Prompt v6 against v4, both orders | `python -m app.agents_platform.evals.judge ab --max-model-calls 200 --a 2026-10-04.v4 --b 2026-11-13.v6` | 41 x 4 = **164** | Y9 | Which version wins in both positions. v6 becomes the default only if it does |
| C2b | Prompt v5, in the same run | `python -m app.agents_platform.evals.judge run --max-model-calls 250 --versions 2026-10-04.v4 2026-11-12.v5 2026-11-13.v6` | 41 x 3 x 2 = **246** | Y9 | Scores of all three side by side |
| C6 | A real embedding model | set `AI_EMBEDDING_PROVIDER`, `AI_EMBEDDING_MODEL`, `AI_EMBEDDING_DIMENSIONS`, then `python -m app.modules.knowledge.reembed --resize-vector` | one embedding call per chunk (not chat calls) | **Y2**: choose the model and add its key | The vectors are replaced. **Retrieval quality still cannot be measured: there is no retrieval harness** (to build with labelled queries; the local hashing embedder can give the baseline for free first) |
| C7 | Forecast intervals against actual output | none yet | 0 chat calls | real telemetry from real homes | The simulator is the only data source, so the forecast's p10 to p90 intervals can only be checked against simulated output until a real inverter feeds the system |

The `--dry-run` / no-`--execute` form of every command prints the plan and sends nothing; the judge's dry run still needs `AI_JUDGE_LLM_MODEL` set because it checks the setup.

### The smallest slice that is worth running

If the budget is small, this order gives the most information per call, and each stage is a decision point you can stop at:

1. **Ping**, 1 call. Proves the key and model.
2. **C3 classifier**, 25 calls. It is the only measurement of a security control; a missed injection here matters more than a style score.
3. **C4 rule drafting**, about 28 calls. Cheap, and the refusal behaviour is what keeps the feature safe.
4. **C5a smoke**, about 24 calls. Real answers through the whole system.

That is about **78 calls** and needs no judge model. C1, C1b, C2 and C2b (82 to 246 calls each) wait for Y9 and Y8.

## 2. Things to know first

* **Your running API container is out of date.** `volta-api-1` was built on 2026-11-09 and has no `/v2/assistant` routes at all (a request returns 404 straight from the API, not from the gateway). The parity run and any live v2 check need a rebuilt API: `docker compose up -d --build api`. That recreates your container, so it was not done.
* **A real-model run cannot make the dashboards or the online judge appear.** Online judge sampling is a different mechanism: it stays off (`AI_JUDGE_SAMPLE_RATE=0`) and is not part of this runbook.
* **The harnesses measure; they change nothing.** None of them edits a setting, a flag, a prompt default or a database row (the rule-drafting run stores nothing; the classifier run does not touch the guard).
* **The numbers describe one model on one day.** Record the model name (each report does) and the prompt version next to any number you keep.
* **Cost.** Prices are not configured (`AI_LLM_PRICES_USD_PER_MILLION` is empty by design, so no figure here would be real). A call is bounded by `AI_LLM_MAX_OUTPUT_TOKENS` (800) on the output side; the judge's input is larger (the case, the facts and the rubric).

## 3. What was prepared in this session

| Piece | Where | State |
|---|---|---|
| Classifier quality harness and 25 hand-labelled grey-zone cases | `app/agents_platform/evals/classifier/` | built; 19 tests; 5 mutation checks; dry run verified; **not run on a model** |
| Rule drafting quality harness and 28 hand-written requests | `app/agents_platform/evals/rules/` | built; 28 tests; 6 mutation checks; dry run verified; **not run on a model** |
| Exact call plans for every existing harness | this file | from their own dry runs |
| A retrieval-quality harness (C6) | — | **not built**: it needs labelled queries and a decision on the embedding model (Y2) |
| A forecast-interval check (C7) | — | **not built**: it needs real data |
