# 20 — Model routing (prepared, tested with fake models only)

Model routing picks the model for each LLM call from facts known **before** the call: the role, how complex the answer is, the user's plan and how much of their token budget is left. A per-model circuit breaker skips a model that keeps failing, and the existing role chain (`AI_LLM_*` plus `AI_FALLBACK_LLM_*`) stays as the last line.

**Nothing here was run against a real model.** Every test uses fakes, and the offline replay (§6) sends nothing. §7 lists the exact commands for a later real test, with call caps.

**Off by default.** While `AI_ROUTING_TIERS` is empty there is no router, the request's model port is the same object as before, and no routing key appears in a call record. `tests/test_model_routing.py` (the "no change" section) and `tests/test_model_routing_api.py::test_without_tiers_the_request_is_exactly_as_before` pin this, and every existing test passes unchanged.

## 1. Where it lives

| File | What it is |
|---|---|
| `app/ai/llm/routing.py` | The **policy**. Pure functions: parsing and validation, the six rules, cost ordering, the per-call hint. No I/O, no clock, no LangChain |
| `app/ai/llm/health.py` | `CircuitBreaker`: per model, in-process, with an injected clock |
| `app/ai/llm/routed.py` | The **executor**. `ModelRouter` is a process singleton holding the table, the prices and the breaker. `RoutedLLM` is one per request and is a `StructuredLLM` |
| `app/ai/llm/gateway.py` | Adds `ainvoke_target` (calls one named model with no fallback, so the router sees that model's own failure), `role_target`, `fallback_target`, and optional `tier` / `route_reason` fields on `StructuredResult` |
| `app/agents_platform/model_routing.py` | The link to the platform: `Admission` → `RequestFacts`, agent results → `RouteHint`, `build_router`, `request_llm`, `describe_routing` |
| `app/agents_platform/evals/routing_replay.py` | The offline replay (§6) |

There are three call sites, each a few lines:

- `build_platform` builds the router at startup, so a bad table stops the process.
- `SupervisorService._build` picks the request's model port with `request_llm`: gated if the model is off, otherwise routed if a router exists, otherwise unchanged.
- The `synthesize` node passes the answer's hint in the call's config metadata (`volta_route_hint`).

Prompts and the planner are untouched.

## 2. The rules

Applied in this order (`routing.decide`):

| # | Rule | Tier | Reason label |
|---|---|---|---|
| 1 | JUDGE role: never routed. It keeps its own explicit model, which must be the stronger one | (role model) | none |
| 1 | ROUTER and GUARD roles: short classifications | fast | `classification` |
| 2 | ANSWER with no hint (an agent's own call, such as Automation Rule drafting) | standard | `default` |
| 2 | ANSWER, one agent, first attempt | standard | `simple` |
| 2 | ANSWER merging two or more agents | strong | `multi_agent` |
| 2 | ANSWER using a planning agent (forecast, optimizer, bill/tariff) | strong | `planning` |
| 2 | ANSWER regenerated after a failed grounding check | strong | `regeneration` |
| 3 | A plan not in `AI_ROUTING_STRONG_PLANS` never gets strong | strong → standard | `+plan_cap` |
| 4 | Less than `AI_ROUTING_LOW_BUDGET_FRACTION` of the daily (or monthly tenant) budget left | any → fast | `+low_budget` |
| 5 | The chosen tier has no configured option | the role's own model, tier `default` | `+unconfigured` |
| 6 | Several options in one tier, **all** of them priced | cheapest first | none |

Rule 2 checks in order: regeneration, then planning, then two or more agents. So a regenerated planning answer is labelled `regeneration`.

Rule 4 steps down *before* the budget is spent. A spent budget still means no model at all, as admission already decides. A budget that is unknown (budgets off, store unreachable, a limit of 0) never steps down.

Rule 5 is deliberate: if you configure only `strong`, simple questions stay on today's model instead of moving to the expensive one.

Rule 6 never assumes a price. If one option in a tier has no price, the configured order is kept. Options are compared on a typical call of 1,200 input tokens and 300 output tokens (the measured size of the v6 prompt, and a typical answer). These figures weigh input against output price; they are not prices.

The executor (`RoutedLLM.ainvoke`) runs one call like this:

```
decision None (routing off, or JUDGE)            → role chain, exactly as before
first candidate whose breaker allows a call      → that model alone (ainvoke_target, no fallback)
   it fails → counted against its breaker, then:
      ROUTER / GUARD  → the error is raised (the caller already has a no-model path: rules, "classifier unavailable")
      ANSWER          → the role chain; or AI_FALLBACK alone if the failed model IS the role model (never the same model twice)
no candidate allowed (every breaker open)        → role chain, tier `default`, reason `+breaker_open`
```

Breaker (`health.py`):

- **closed**: calls go through. Consecutive failures are counted, and a success resets the count.
- **open**: `AI_ROUTING_BREAKER_FAILURES` consecutive failures open the breaker. While it is open, the model is skipped for `AI_ROUTING_BREAKER_COOLDOWN_SECONDS`.
- **half-open**: after the cool-down, exactly one probe call goes through. A success closes the breaker. A failure opens it again for a full cool-down. A probe that never reports back (its request was cancelled) is replaced after one cool-down.

Any exception from the routed call counts as a failure: transport errors, timeouts, unparseable output, a missing key.

## 3. Configuration

All settings are in `.env.example` with their defaults. Each default in `.env.example` equals the one in `AISettings`; a test checks this.

| Setting | Default | Meaning |
|---|---|---|
| `AI_ROUTING_TIERS` | empty (off) | JSON, for example `{"fast": ["groq:llama-3.1-8b-instant"], "standard": ["google_genai:gemini-3.5-flash-lite"], "strong": ["anthropic:<model>"]}`. Each tier is a list of equivalent `provider:model` options, or a single string. The string is split on the first colon, so `openrouter:vendor/model:free` works |
| `AI_ROUTING_STRONG_PLANS` | `plus` | Plans whose answers may use strong |
| `AI_ROUTING_LOW_BUDGET_FRACTION` | `0.1` | Below this share of budget left, every call uses fast |
| `AI_ROUTING_BREAKER_FAILURES` | `3` | Consecutive failures that open a model's breaker |
| `AI_ROUTING_BREAKER_COOLDOWN_SECONDS` | `30` | How long an open model is skipped before one probe |
| `AI_LLM_PRICES_USD_PER_MILLION` | empty | Existing setting. When every option in a tier has a price, rule 6 orders that tier |

What stops startup (`build_platform`), each with a clear message:

- invalid JSON
- an unknown tier name
- an empty tier
- an option without a provider or a model
- the same option listed twice in a tier
- an unknown provider
- an unknown plan in `AI_ROUTING_STRONG_PLANS`

Model-level settings (temperature, output tokens, timeout, retries, structured-output method) remain global (MR8).

## 4. Observability

- **Call record** (`llm_calls`, `AgentResult.llm_calls`): a routed call adds `tier` and `route_reason`. An unrouted record keeps exactly its old keys.
- **Response meta** (v2): `meta.model_tier` and `meta.route_reason` for the call that wrote the answer. They are null when routing is off or no model wrote the answer.
- **Prometheus**:
  - `volta_llm_route_decisions_total{role,tier,reason}`: one per routed call, where `tier` is `fast`, `standard`, `strong` or `default`.
  - `volta_llm_breaker_transitions_total{model,state}`: one per breaker transition. Opening a breaker is also logged as a warning.
- **Traces**: the hint rides in the LangSmith metadata as `volta_route_hint`.
- **Admin** (`GET /v2/assistant/admin/platform` → `routing`): shows `enabled`, the tiers in the order a call tries them (after cost ordering), `strong_plans`, `low_budget_fraction`, and the state and failure count of each model's breaker in this process.
- **Preflight** (`llm.routing` check):
  - **PASS** when routing is off, or when every tier model can be built. The detail then gives the shape, the plan rule, the budget rule and the breaker settings, and says which tiers keep their configured order because not every option has a price.
  - **FAIL** on a table that would stop startup, a provider package that is not installed, a missing key, or a broken price table.
  - **WARN** when a routed model is also the judge model, because the judge would then grade its own answers.

## 5. Tests

| File | Tests | What it pins |
|---|---|---|
| `tests/test_model_routing.py` | 66 | The "no change" guarantee; parsing and startup validation; each of the six rules; the hint; every breaker transition; the executor (chosen model, open breaker skipped, next equivalent option, last line, no second call to a failed role model, classifications not retried, error types, metrics); facts from admission; the graph (a two-agent answer goes to strong and the response shows it; one agent goes to standard and its regeneration to strong); `ainvoke_target`; preflight; `.env.example`; the smoke harness under routing (each attempt charged, the cap refuses the retry) |
| `tests/test_routing_replay.py` | 6 | The full-dataset tier shape (below); the plan cap, the budget step-down and the cost estimate on a 3-case subset; the CLI |
| `tests/test_model_routing_api.py` | 3 | Over HTTP: a routed request is answered by the chosen tier and says so; the same request without tiers is unchanged; the admin page shows the table |

## 6. Offline evaluation: the cost shape with zero calls

```
cd backend
PYTHONPATH=. ./venv/bin/python -m app.agents_platform.evals.routing_replay                  # placeholder tiers, free and plus
PYTHONPATH=. ./venv/bin/python -m app.agents_platform.evals.routing_replay --use-env        # your AI_ROUTING_TIERS and prices
PYTHONPATH=. ./venv/bin/python -m app.agents_platform.evals.routing_replay --plan plus --budget-fraction 0.05 --json
```

How the replay works:

- It runs all 250 cases of `trajectories.jsonl` through the real graph (real classification, planning, synthesis and output gate), with the scripted model behind the real `RoutedLLM`.
- It counts which tier would serve each call.
- It re-checks every case, because routing must never change a trajectory.
- Turns that carry a `tier` in the dataset keep it.
- It prints a USD figure only when every serving model has a price.

Measured on 2026-11-21, with placeholder tiers and a full budget (239 calls, matching the trajectory eval's 29 router + 205 answer + 5 guard calls):

| Plan | fast | standard | strong | Failed (scripted) | Cases unchanged |
|---|---|---|---|---|---|
| free | 33 (29 router, 4 guard) | 204 | 1 (a turn whose dataset tier is plus) | 1 | 250/250 |
| plus | 33 | 100 | 105 (73 planning, 32 multi-agent) | 1 | 250/250 |
| plus, 5% budget left | 238 | 0 | 0 | 1 | 250/250 |

The failed call is the dataset's "guard model unavailable" case. For plus users, 105 of 205 answer calls (51%) would go to strong. That is the main cost lever (MR10).

## 7. Testing later with real models (not run)

The standing rule is the same as [19](./19-real-model-runbook.md): ask first, use small models, and set a hard cap. At most 2 or 3 real calls per session.

| Step | Command (from `backend/`) | Real calls |
|---|---|---|
| 1. Configuration | Set `AI_ROUTING_TIERS` in `.env` (small models, for example the same cheap model in every tier with different names, or two cheap providers), then `PYTHONPATH=. ./venv/bin/python -m app.agents_platform.preflight --offline` and look at `llm.routing` | 0 |
| 2. Cost shape for your table | `PYTHONPATH=. ./venv/bin/python -m app.agents_platform.evals.routing_replay --use-env` | 0 |
| 3. Smoke dry run | `PYTHONPATH=. ./venv/bin/python -m app.agents_platform.evals.smoke --max-calls 2 --questions <file>`. The plan line says `model routing ON (plan plus): …` | 0 |
| 4. One standard and one strong answer | Write `<file>` with two lines (below), then the same command with `--execute` | **at most 2** (the cap refuses anything more, including a routed retry) |
| 5. Optional: the API path | Start the API with the same `.env`, then `python -m app.agents_platform.evals.parity --base-url http://127.0.0.1:8000 --max-model-calls 2`. v1 is not routed, so one question costs one v1 and one v2 call. Check `meta.model_tier` and `meta.route_reason` in the v2 response | **2** |

`<file>` for step 4:

```
{"id": "r-simple", "question": "Why is the battery discharging?", "route": "single", "agents": ["energy_insight"]}
{"id": "r-multi", "question": "What does fault code E04 mean and how is my battery?", "route": "multi", "agents": ["energy_insight", "knowledge"]}
```

What to look for in step 4:

- In `smoke_report.json`, `questions[].answer_tier` should be `standard` and then `strong`.
- `/metrics` (API path only) should show `volta_llm_route_decisions_total`.

The smoke harness sets `AI_LLM_MAX_RETRIES=0` and no fallback, so one charged call is one request. Every routed attempt passes through the cap (`CallCappedTargetedLLM`). A breaker test against a real provider needs a failing model, which still makes HTTP requests: it is not proposed, because the fake-model tests already cover every transition.

## 8. Known limits

| # | Limit |
|---|---|
| MR1 | A failed routed **answer** sends a second request (the role chain), plus the chain's own `AI_FALLBACK` if it also fails: at most 3 requests per answer call, compared with 2 before. This lasts until the breaker opens, which takes 3 failures per process per 30 s by default. A routed ROUTER or GUARD call is not retried, so while routed it also loses the role chain's fallback. Its caller falls back to rules or "classifier unavailable" |
| MR2 | Breaker state is per process (in memory, not Redis). With N API workers, a dead model costs up to N × 3 failed calls per 30 s cool-down before every worker skips it. Redis sharing was not built: it would add a round trip to every model call |
| MR3 | Only errors and timeouts trip the breaker. A model that is slow but answers inside `AI_LLM_TIMEOUT_SECONDS` is never skipped (there is no latency-based tripping). A request cancelled mid-call (the deadline, or a client that walked away) is not counted; a lost probe is replaced after one cool-down |
| MR4 | Calls served by the role chain (tier `default`) update no breaker. As before routing, a primary failure hidden by `with_fallbacks` cannot be seen |
| MR5 | Only the v2 supervisor request path is routed, plus the smoke harness. The v1 assistant, ambient polish (`narration.py`), the judge sampler, the judge, classifier and rules eval harnesses, and the preflight ping all keep the role model. Inside a routed request, an agent's own model call (Automation Rule drafting) has no hint, so it goes to standard |
| MR6 | Cost ordering uses a fixed typical token mix (1,200 in, 300 out). Prices are keyed by model name only, so two providers serving the same model name share one price. Prices remain unverified configuration |
| MR7 | The budget share is the admission snapshot. It does not include this request's own hold or concurrent requests, so the 10% line is approximate by up to one reservation (`AI_BUDGET_RESERVE_TOKENS`, 2,000) per concurrent request |
| MR8 | Temperature, output tokens, timeout, retries and the structured-output method are global, not per tier. A routed model that needs `function_calling` forces `AI_LLM_STRUCTURED_OUTPUT_METHOD` for every model |
| MR9 | The replay counts calls with stub agents and a scripted model that is always grounded, so it shows 0 regenerations. Real regenerations go to strong (plus) and add to that tier. It has no real token counts, so a USD figure is the typical-mix estimate |
| MR10 | For plus users, 51% of answer calls (105/205 in the replay) would use strong. To spend less, leave `strong` unconfigured (rule 5 keeps those calls on the role model) or empty `AI_ROUTING_STRONG_PLANS` |
| MR11 | The hint is added to the answer call's config metadata even when routing is off. It changes nothing except an extra metadata key on the LangSmith trace |
| MR12 | `meta.model_tier` follows the same "last ANSWER call" rule as `meta.model`. On an Automation Rule turn, that is the agent's drafting call |
| MR13 | `AssistantMeta` has two new fields, null when unused. v1 responses carry them as null too |
| MR14 | Routing is layered on top of the role models; it does not replace them. `is_available(role)` still asks whether the **role** model can be built (the node uses it to decide whether to call a model at all), and the role chain is the last line. So `AI_LLM_*` (and its key) must stay configured even when every tier is set. Preflight's `llm.answer` check already fails without it |
