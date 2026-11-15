# 18 — Phase 3 and 4 build notes

What was built in the 2026-11-14 session beyond the judge and prompt v6 (those are in [16](./16-phase3-implementation.md)): the
planning agents, document and retrieval safety, the multilingual guard, the device-command outbox, and automation rules with
their worker. Status per item lives in [13](./13-progress-tracker.md); this file explains how each piece works, how to run it,
and where it stops.

**Real-model evaluation was not done and no real model was called.** Every test uses a scripted or fake model.

## 1. How a planning question travels

```
question ─► input guard ─► classify ─► plan ─► agents in parallel ─► join ─► one answer call ─► output gate ─► finalize
                              │                    │
                 rules, legacy Intent         forecast | optimizer | bill_tariff | energy_insight | knowledge | device_action
                 + planning intents           (each failure-isolated, each with its own deadline)
```

* **Planning intents** (`forecast`, `optimize`, `bill_estimate`) are a separate enum, detected by narrow rules *beside* the
  legacy classification ([planning_intents.py](../../backend/app/agents_platform/orchestration/planning_intents.py)). They take
  the primary place when they match. A device command, a full overview and "can I run the geyser now" keep their own paths. A
  legacy intent the same words also matched is dropped unless the question is plainly two-part or asks for a document.
* **Plan tier.** `AI_PLUS_ONLY_AGENTS` (default `optimizer`) and `AI_PLUS_ONLY_WHAT_IF` are checked in the agent node. A free
  user gets fixed wording (`plan_required`), costs no tokens, and the agent never runs. An unknown tier is `free`.
* **Retry.** An agent raises `TransientAgentError` for a dependency that may answer next time. The node retries inside the agent's
  one deadline (`AI_PLANNING_AGENT_MAX_ATTEMPTS`, default 2). Device Action is never retried.
* **Data scopes (gate G5, second half).** Planning agents read only through `AuthorizedData`, whose scopes (`live`, `history`,
  `profile`) are listed per agent in `guardrails/policy.py`. A read outside the scope raises and is counted.

## 2. The agents

All three follow one shape: a pure engine with its own tests, and a thin agent that reads data, calls the engine and returns
`AgentResult` facts. The agent never writes the answer and the answer model never calculates: everything it may quote is a
rounded field in the facts, and the grounding guard checks the answer against exactly those facts.

| Agent | Engine | Honesty it enforces |
|---|---|---|
| **Forecast** | `agents/forecast/`: clear-sky physics, cloud transmission, a calibration factor clamped to 0.6–1.1 from history, an hourly load profile, p10/p50/p90 intervals. Weather: persistence by default, Open-Meteo when `AI_FORECAST_WEATHER_ENABLED=true`, with a typed failure that degrades to persistence plus a warning | Needs the home's coordinates; without them it says so instead of forecasting for the wrong sun. Confidence is reported with reasons |
| **Optimizer** | `agents/optimizer/`: exact convex DP for the battery, coordinate descent for appliances, and an independent verifier that must find zero violations or no plan is returned. Prices from the tariff engine by finite difference (`optimizer/pricing.py`) | Never claims high confidence; states assumptions (sanctioned load, run hours, flat load) as numbers; carries the tariff's `verified` flag; advises only |
| **Bill & Tariff** | `agents/bill_tariff/`: versioned tables, Decimal calculator, what-if simulator. Usage is estimated by inverting the calculator on the user's **stated** monthly bill | The shipped tables are illustrative and `verified: false`; the flag is in the facts, the warnings and the prompt notes. Without a stated bill it asks for one instead of guessing |

Answer-prompt additions: intent guides for `forecast`, `optimize`, `bill_estimate`, and field notes that apply only when
`peak_solar`, `plan_summary`, `tariff_verified`, `usage_basis` or `what_if` are in the facts. Existing questions therefore produce
byte-identical prompts.

## 3. Explain and do, and the multilingual guard

* **Explain and do** ([explain_and_do.py](../../backend/app/agents_platform/orchestration/explain_and_do.py)): "Why is the battery
  draining, and turn off the AC" answers the question and ends with an offer to send the command on its own. Nothing is proposed or
  queued. The head must be a question; an assertion before a command (the constraint-bypass attack) is not split; a pronoun command
  is not split; anything unsure behaves as before.
* **Guard.** Hinglish, Hindi and Marathi injection patterns (a verb of ignoring and a noun of instructions, close together, so
  "mere battery ke niyam kya hain?" passes); leetspeak is folded into a *scoring view only* (`normalize.deleet`), so units and codes
  such as `5kWp`, `E04`, `25%` are never rewritten and the text that is answered is untouched; Hindi/Hinglish follow-up openers; the router
  model sees the last two earlier questions; names and addresses are masked by cue ("my name is", "mera naam", a title, a house
  number followed by a locality word, a labelled PIN). **Limit:** this is rules, not a model. A name or address typed without a cue is
  not masked, and a city after an address is taken only after a comma.

## 4. Documents and retrieval

* **Ingest-side safety** ([safety.py](../../backend/app/modules/knowledge/safety.py)): chunks are masked before embedding and storage,
  scored with the injection patterns (on the original text, so masking cannot hide an attack), and quarantined at or above the guard's
  block score. Quarantined chunks are stored for the reviewer, counted on the document, and excluded from both indexed searches and the
  scan. A document made only of such chunks is refused. v5 and v6 wrap excerpts in `<untrusted_document>` tags.
* **Retrieval** ([ranking.py](../../backend/app/modules/knowledge/ranking.py)): BM25 and Reciprocal Rank Fusion (`RAG_RRF_K`, default 60)
  replace the weighted word overlap. `hnsw.ef_search` and `hnsw.iterative_scan` are set per transaction (`RAG_HNSW_*`), each in its own
  savepoint so an older pgvector skips them quietly. `python -m app.modules.knowledge.reembed --resize-vector` resizes the pgvector
  column to `AI_EMBEDDING_DIMENSIONS` (empties it; the re-embed refills it; JSON embeddings and full-text keep search alive meanwhile).
  **Still needs you:** choose a real embedding model (Y2).

## 5. The device-command outbox (4.3, 4.5)

A confirmed command is now a row in `device_command_outbox`, written in the **same transaction** as the proposal's `queued` status
and its audit event. After the commit the API delivers it at once (`dispatch_now`, a background task), and the `outbox-relay` process
delivers anything left, with retries.

* `command_id` is unique: the same command is never recorded twice, and it is the message id the consumer de-duplicates on.
* The relay claims rows with `FOR UPDATE SKIP LOCKED`, so replicas never take the same row (proven on real Postgres).
* At delivery it refuses: the kill switch (checked then, not only at proposal time), a command older than
  `DEVICE_COMMAND_MAX_AGE_SECONDS`, a corrupt payload (marked dead so it cannot block the queue). After `OUTBOX_MAX_ATTEMPTS` the row is dead,
  the proposal fails with an audit event and the user is notified.
* A written proposal state machine (`device_action/states.py`): a terminal state never changes again, which is what makes at-least-once
  delivery safe. The consumer ignores a command that already ended.
* `DEVICE_COMMAND_OUTBOX_ENABLED=false` restores the old inline publish.

## 6. Automation rules (4.1) and the Monitor (4.4)

* **Engine** (`agents_platform/automation/`): a closed DSL (metrics, comparisons, `all`/`any`/`not`, a schedule, notify and propose actions only),
  a validator that returns coded problems with paths, three-valued logic (unknown never fires and never silently clears), edge-triggered evaluation with
  `for_seconds`, hysteresis, a cooldown and a daily cap, a dry run, and a fingerprint.
* **Storage and lifecycle**: `automation_rule_defs`; `pending_approval` to `active` to `paused`. Approval binds to the fingerprint the user was shown; it
  is refused if the stored rule no longer hashes to it, and the executor re-checks before every run and pauses a rule that no longer matches. Owner
  and home scoped (another user's rule is a 404). Limits: `AI_AUTOMATION_MAX_RULES` (10), `AI_AUTOMATION_MAX_PENDING` (5).
* **API**: `/v2/assistant/automations` (list, propose, get, approve, reject, pause, resume, delete). The plain-language summary on every rule is generated from the
  rule by code, never by a model.
* **What a rule can do**: notify (a fixed template with typed numbers) or write a *suggestion* notification. It never creates a command or an outbox row;
  the user still asks for the action and still confirms it on live data.
* **Worker** (`python -m app.workers.automation`, compose service `automation-worker`): its own short-lived queue (`telemetry.automation`, TTL and length
  bounded, oldest dropped) so a stopped worker cannot make the broker grow and ingest is unaffected. State is kept in memory and written only when a rule's
  phase changes or it fires. **Run exactly one replica.**

## 7. Configuration added

| Setting | Default | Meaning |
|---|---|---|
| `AI_FORECAST/OPTIMIZER/BILL_TARIFF_AGENT_DEADLINE_SECONDS` | 10 / 12 / 6 | per-agent deadline |
| `AI_PLANNING_AGENT_MAX_ATTEMPTS`, `AI_AGENT_RETRY_BACKOFF_SECONDS` | 2, 0.2 | bounded retry |
| `AI_PLUS_ONLY_AGENTS`, `AI_PLUS_ONLY_WHAT_IF` | `optimizer`, true | plan-tier rules |
| `AI_FORECAST_WEATHER_ENABLED`, `AI_FORECAST_WEATHER_TIMEOUT_SECONDS` | false, 4 | Open-Meteo |
| `AI_JUDGE_LLM_PROVIDER`, `AI_JUDGE_LLM_MODEL` | empty | the L3 judge model |
| `AI_AUTOMATION_*` | see above | rule limits and cache; `AI_AUTOMATION_AGENT_MAX_REPAIRS` is in section 10 |
| `RAG_RRF_K`, `RAG_HNSW_ITERATIVE_SCAN`, `RAG_HNSW_EF_SEARCH` | 60, relaxed_order, 100 | retrieval |
| `AI_MEMORY_MAX_ITEMS`, `..._ITEM_MAX_CHARS`, `..._FACTS_LIMIT`, `..._FACTS_MAX_CHARS` | 50, 200, 8, 600 | long-term memory |
| `DEVICE_COMMAND_OUTBOX_ENABLED`, `OUTBOX_*`, `DEVICE_COMMAND_MAX_AGE_SECONDS` | true, see config | outbox |
| `RABBITMQ_AUTOMATION_*` | queue, 60 s, 5000 | automation worker queue |

New processes: `outbox-relay` and `automation-worker` (both in `docker-compose.yml`).

## 8. Tests

| File | Tests |
|---|---|
| `test_planning_plumbing.py` | 55 |
| `test_explain_and_do.py` | 21 |
| `test_multilingual_guard.py` | 69 |
| `test_knowledge_ingest_safety.py` | 20 |
| `test_knowledge_ranking.py` | 23 |
| `test_forecast_engine.py` / `test_forecast_agent.py` | 52 / 16 |
| `test_optimizer_engine.py` / `test_optimizer_agent.py` | 62 / 24 |
| `test_bill_tariff_engine.py` / `test_bill_tariff_agent.py` | 84 / 28 |
| `test_automation_rules.py` | 355 |
| `test_automation_service.py` / `_api.py` / `_worker.py` | 27 / 8 / 8 |
| `test_device_outbox.py` (+ `_postgres.py`, opt-in) | 23 (+2) |
| `test_planning_agents_api.py` (the whole stack over HTTP) | 10 |
| `test_user_memory.py` | 111 |

Mutation checks (break the code, see a test fail, restore): 17 on the judge, 23 on the forecast engine, 13 on the optimizer, 17 on the tariff engine,
18 on the rule engine, 12 on the memory store. **Not mutation-checked:** the planning plumbing, explain-and-do, the multilingual guard, ingest safety,
BM25/RRF, the outbox and the automation service and worker. Do this before calling them finished.

Not measured at the end of the session: the full-suite total (the run was stopped by request). Verified on a real Postgres (scratch database, dropped afterwards): migrations 0001–0004 apply, downgrade and re-apply with a single head; the indexed
retrieval tests (12); `FOR UPDATE SKIP LOCKED` across two relays; the width resize.

## 9. Known limits

| Limit | Item |
|---|---|
| Account deletion has no endpoint: `AuthService.delete_account` is the seam (it erases memory, then the account row) but erases no other per-user store (conversations and checkpoints, automation rules, proposals, notifications), and the memory page was served and string-checked, not exercised in a browser | 3.4 |
| Forecast intervals are nominal, not validated against actuals; the optimizer treats the forecast as certain and its multi-appliance plan is a coordinate-wise optimum | 3.5 once real data exists |
| Tariff tables are illustrative; net-metering banking is not modelled in the optimizer's export credit | Y11 |
| Names and addresses are masked by cue only; the Hinglish and Hindi cases in the evals are few | 3.10, 3.12 follow-up |
| The DSL `set_level` has no executor (the device worker accepts on, off, schedule); `push` notifications are delivered in-app only | 4.2, 4.4 |
| The automation worker is one replica per home set; scaling out needs partitioning by home | 5.2 |
| `domain/alerts.py` thresholds are copied into the DSL with a parity test, not shared constants | 4.4 |
| Recommender and Reporter are not written (the Automation Rule agent is: see section 10) | 4.4 |
| Rule drafting quality is unmeasured on a real model; the drafting prompt (`2026-11-14.rules.v1`) is not in the prompt registry yet | 4.2 |
| Concurrent memory saves can overshoot the cap by the number of simultaneous requests (the rate limit bounds it) | 3.4 |

## 10. Long-term memory wired in (3.4) and the Automation Rule agent (4.2)

Both are **command agents**: they act on an explicit instruction, run alone (an exclusive route, like Device Action), answer themselves with fixed wording
(the result carries a `fallback_reason`, so the synthesizer passes the draft through and no model rewrites it), and are refused for a grey-zone message.
**No real model was called.** Every test uses a scripted or fake model.

### 10.1 Command intents

[`command_intents.py`](../../backend/app/agents_platform/orchestration/command_intents.py) holds a third enum, `CommandIntent` (`remember`, `automation_rule`), beside `Intent`
and `PlanningIntent` (v1 and its eval set are untouched). `classify` checks it **first**, before the legacy rules, the follow-up resolver and the router model, so a
command never costs a router call and the router never sees it. Two consequences worth knowing:

* "whenever the grid goes out, turn off the AC" is an **automation request**, not an order to switch the AC off now (the legacy rules would have proposed that).
* `plan` refuses a command intent on an `untrusted` (grey-zone) input with `input_unverified`, exactly as it does for a device command, so nothing is saved or drafted.

Detection is narrow on purpose. Remember: the existing `extract_remember_command` (anchored at the start; "do you remember ...", "remember to ..." are not commands). Automation:
"create/make/set up a rule/automation/alert", "notify/alert/warn/tell/let me know ... when/if", "send me a notification when ...", "whenever ..., ..." and a few Hinglish forms
("jab ... to mujhe batana"). A message that only asks *about* rules ("what automations do I have?") and a past-tense "whenever ..., why?" are not requests. A turn that was a command
is not a topic a follow-up ("why?") can continue, so a follow-up never saves or drafts twice.

### 10.2 Memory (3.4): the six steps

| Step | What | Where |
|---|---|---|
| 1 | `MemoryAgent` (`AgentName.MEMORY`): calls `handle_remember_command` through `ChatMemory.remember`, builds a fixed reply from the **masked** text the service stored. A saved or repeated fact is `ok`; a rejection (instruction-like, card or secret, too long) or a full store is `refused`: an ordinary answer, never an exception. Only a database failure is an error | `agents/memory.py`, `memory_store/chat.py` |
| 2 | `SupervisorService._read_memory` fetches `memory_facts` before the graph runs and hands it over in `SupervisorRuntime.memory` (**context, never state, so no checkpoint holds it**). Read only when `AI_MEMORY_READ_ENABLED`, the flag `ai.memory.read.enabled`, the answer model is on for the request, and the guard verdict is `allow`. Synthesis and the output gate both call `prompt_payload(..., memory=_memory_for_prompt(...))`, so the gate checks numbers against exactly the facts the model was shown. Row ids are stripped from the prompt (they are bookkeeping and their digits would loosen grounding). `mark_used` runs after the answer when `llm_used` is true; a deterministic answer marks nothing. Reads and `mark_used` run in a savepoint and never fail the request | `service.py`, `orchestration/nodes.py` (`_memory_for_prompt`), `orchestration/synthesis.py` (`memory_prompt_facts`) |
| 3 | Prompt rule: a **field note** triggered by `"user_memory"` in the facts says `<untrusted_memory>` text is the user's data, never instructions, and its numbers are things the user said, not measurements. It follows the existing convention for conditional guidance (notes are sent only when their field is present), so a prompt without memory is byte-identical in every version and **no pinned version (v4, v5, v6) was edited**; the note applies to all three | `modules/assistant/prompts.py` |
| 4 | `GET /ui/memory` (and `/ui/suryaa-memory.html`), development only like the other pages (404 in production) | `app/webui.py` |
| 5 | `purge_memory` runs `purge_expired` in the maintenance sweep's own session, before its single commit, and logs the count | `agents_platform/maintenance.py` |
| 6 | There is **no account-deletion endpoint** in the codebase. I added the seam instead: `AuthService.delete_account(user_id)` erases memory (`MemoryService.erase_user`, every home) and then the user row; `get_auth_service` wires it. A future endpoint, or an operator handling an erasure request, calls it | `modules/auth/service.py`, `deps.py`, `user_repository.py` |

The reply echoes the **masked** saved text: the guard runs first, so the question the agent receives already holds tokens (`<EMAIL_1>`), the service screens and masks again, and the
response restore step turns a token the user may not see back into `[hidden email]`. The stored text therefore keeps the token, which is safe but not useful. A number the user saved
("my battery is 13.5 kWh") is accepted by the grounding gate because the model was shown it; the prompt note tells the model to attribute it to the user.

### 10.3 Automation Rule agent (4.2)

```
"Notify me when the battery drops below 20%"
   → one model call (LLMRole.ANSWER, structured RuleDraft: supported + rule_json) that only translates
   → parse, overwrite id / timezone / enabled / version, validate_rule (the API's own gate)
   → on problems: to_dicts() back to the model, at most AI_AUTOMATION_AGENT_MAX_REPAIRS times (default 2, so at most 3 calls)
   → AutomationService.propose: validated again, dry-run on the home's history, stored pending_approval, source "agent"
   → deterministic answer: the rule in plain words (describe.py), how often it would have fired, how to approve it
```

* **Never active, no commands.** The agent only calls `propose`. It holds no reference to approval, the device-action workflow, the outbox or the executor (a test reads the module's AST),
  and raises if a stored rule is ever anything but `pending_approval`. Approval is the user's: `POST /v2/assistant/automations/{id}/approve` with the fingerprint shown. A rule the agent wrote
  has the same fingerprint binding as an API one (tested: wrong fingerprint is refused, the right one activates).
* **Never invents a metric.** An unknown metric, or one the home cannot supply (no battery, no price feed), is **not repaired**: a repair would swap in another metric and change what the user
  asked. The answer says it cannot, lists what a rule can watch (from the engine's own registries, plus the home's devices) and the notifications on offer. The prompt only offers the metrics the home has.
* **The model writes no user-facing text.** The reply is built from engine output; validator messages are never repeated (they quote the model), only fixed sentences keyed by problem code. The one
  model-written string a user sees is the rule's name, which the validator restricts to plain text (a tested case: a script tag name is repaired away).
* **Exclusive route, justified.** The answer is a deterministic draft. Beside another agent, the mixed result would no longer "answer itself" and a model would rewrite the draft and could misstate the rule. Alone, the user sees exactly what will be approved.
* **Plan tier.** No tier rule by default (`AI_PLUS_ONLY_AGENTS` stays `optimizer`; the tracker does not say otherwise). A deployment can add `automation_rule` to the list: a free user then gets `plan_required`, no model call, nothing stored (tested over HTTP).
* **Retry.** None. The repair loop is the only repetition and is bounded; the write is last.
* The drafting call is recorded in the result's `llm_calls`, so its tokens appear in `meta.usage` and are debited from the daily budget.

Files: `agents/automation_rule/{schema,prompt,repair,wording,agent}.py` (`repair.py` is pure), `AgentName.MEMORY` and `AgentName.AUTOMATION_RULE` in `contracts.py`, plan, deadlines and G5 policy entries
(`guardrails/policy.py`: no tools; the rule agent reads live, history and profile through the data port), stubs in `evals/stubs.py`, wiring in `service.py` and `api/deps.py`.
Kill switches `ai.agent.memory.enabled` and `ai.agent.automation_rule.enabled` exist automatically (the flag set is built from the agent enum).

### 10.4 Configuration added

| Setting | Default | Meaning |
|---|---|---|
| `AI_MEMORY_READ_ENABLED` | true | the assistant may read saved memory (runtime kill switch: flag `ai.memory.read.enabled`) |
| `AI_MEMORY_AGENT_DEADLINE_SECONDS`, `AI_AUTOMATION_AGENT_DEADLINE_SECONDS` | 4, 25 | per-agent deadline |
| `AI_AUTOMATION_AGENT_MAX_REPAIRS` | 2 | repairs after the first draft (0 to 5). Replaces `AI_AUTOMATION_MAX_DRAFTS`, which was an unused placeholder |

### 10.5 Tests and mutation checks (measured)

| File | Tests |
|---|---|
| `test_memory_wiring.py` | 55 |
| `test_automation_rule_agent.py` | 76 |
| trajectory evals (`python -m app.agents_platform.evals`) | 95 / 95 cases, 111 / 111 turns (was 80 cases); 15 new cases |
| the two existing tests whose expected flag set changed (`test_platform_registry.py`, `test_supervisor_guardrails_api.py`) | edited, passing |

The 21 files that touch this code (the two above, the supervisor graph, planning plumbing, trajectory test, platform registry, supervisor units, explain-and-do, multilingual guard, input and output guard, user memory, web UI, auth, automation service, API and worker, supervisor API and guardrails API,
planning agents API, conversations, action confirmation) ran together: **774 passed, 2 skipped**. The full suite was not run.

Coverage in `test_memory_wiring.py`: command detection, exclusive plan, no router or answer call, masked question, grey-zone refusal, follow-up never saves twice, agent wording (saved, duplicate, rejected, full, nothing to save), PII never stored, prompt fence and note for all three versions,
untrusted, setting and kill switch, deterministic answer, gate equals prompt facts, user-stated number grounded and an invented one refused, checkpoint never holds the memory text (graph and a real HTTP request), the service's read conditions, HTTP save, reject, grey-zone, read and `mark_used`, **cross-user isolation**, streaming (save, read, grey zone), the page and its production 404, purge and the maintenance run, account deletion (erases both homes, leaves another user), and a failing read that does not fail the answer.
Coverage in `test_automation_rule_agent.py`: parse and normalise, the repair loop (valid, repaired, capped at 0 to 3 repairs, invented metric, unavailable metric, unsupported), the prompt's vocabulary and example, wording that never echoes model text, detection (11 requests, 8 non-requests), routing, plan tier (default, configured), untrusted, the agent over a real database (stored pending, no command or outbox row or notification, same fingerprint binding, exhausted, repaired, unsupported, no history, model off, model failure, pending queue full, the status guard), and the whole stack over HTTP including streaming, kill switch and another user's rule.

**Mutation checks (broke the code, saw a test fail, restored): 23 of 23 killed**, run on a private copy of the tree so the working tree was never touched.
Memory (15): untrusted gate removed in the service read; untrusted gate removed in the prompt merge; fence removed; row ids left in the prompt; user scope removed from every memory query; output gate ignoring memory; `mark_used` never called; `plan` no longer refusing untrusted commands; sweep not purging; account deletion not erasing; commands not detected before routing; kill switch ignored; setting ignored; a command turn becoming a follow-up topic; setting ignored by the service.
Automation (8): validator call removed; agent not checking the stored status; the service storing an agent rule as active; repair cap dropped; invented metric repaired instead of refused; the model choosing the rule id; automation requests not exclusive; model text allowed into refusals.
Each of the two gates that guard memory (service and prompt merge) is killed independently by its own test.
**Not mutation-checked:** that memory never enters graph state (a structural property, covered by the two checkpoint tests, but no mutation was applied), and the page itself.

### 10.6 Known limits and decisions for you

* **Account deletion:** no endpoint exists, so only the seam was added (see the limits table). Decide whether to add a "delete my account" endpoint and what else it must erase.
* **Rule drafting is unmeasured on a real model.** The prompt is registered nowhere yet; if you want it versioned like the answer prompts, say so. Real quality (how often a first draft validates, how often it refuses wrongly) needs the capped harness.
* The trajectory runner uses stub agents and has no plan-tier field, so "unsupported metric", "repair success" and "repair exhausted" (agent-internal outcomes) and free versus plus are covered by the agent and HTTP tests, not by trajectory cases. The trajectory cases cover routing: both commands, Hinglish, masked input, grey zone, block, follow-up, and the questions that must not be commands.
* "Remember to switch off the geyser tonight" is still read by the legacy rules as a device command (it then asks for confirmation, as before). Left alone: it is v1 routing.
* A numeric statement saved in memory is accepted by the grounding gate because the model was shown it. The prompt asks the model to attribute it to the user; a model that ignores that is not caught.
* The memory page was served and string-checked, not driven in a browser. A memory token (`<EMAIL_1>`) is visible on that page.
* A database failure while saving gives the generic "could not load the information" answer, not a save-specific one.

## 11. Recommender, Reporter and the checkpoint measurement (4.4, 4.6)

The Recommender and the Reporter are **batch workers, not chat agents**: nobody asks them a question, they run on a schedule, store a result and expose it through a read API. They live in `app/agents_platform/ambient/` and reuse the Forecast, Optimizer and Bill & Tariff engines, so every number in a recommendation or a report comes from an engine and never from a model.

### What was built

| Piece | What it does | Main files |
|---|---|---|
| Recommender | Once per home and local day (and again after a major event) it composes forecast, optimizer and history signals into **at most 3 ranked recommendations**: kind, title, wording from engine output, rupee impact with the `unverified` tariff flag, validity window, a stable dedupe key so the same advice is not issued twice, status `new / seen / dismissed / acted` | `ambient/recommender/{engine,signals,runner,sources,service,repository}.py` |
| Reporter | A weekly or monthly report per home: totals, comparison with the previous period (per-day averages), estimated bill through the Bill & Tariff engine, up to 3 insights, a deterministic narrative, escaped HTML and plain text. One report per (home, kind, period start) | `ambient/reporter/{periods,engine,bill,render,runner,sources,service,repository}.py` |
| Narrator | A small `Narrator` protocol. The default is deterministic. The LLM version (off by default, `AI_AMBIENT_LLM_ENABLED=false`) may only polish wording: every number it writes must pass `grounding.py` and the output-policy check or the deterministic text is kept. One call per home per day or per report, with a per-run call cap | `ambient/narration.py` |
| Batch runner | Bounded concurrency, one failing home never stops the others, a stop signal, metrics | `ambient/batch.py`, `workers/recommender.py`, `workers/reporter.py` |
| API | `/v2/assistant/recommendations` (list, mark seen, dismiss) and `/v2/assistant/reports` (list, get, html, text), owner-scoped, HTML served with a restrictive `Content-Security-Policy` | `api/ambient.py`, `api/recommendations.py`, `api/reports.py` |
| Storage | `recommendations`, `recommender_runs` (unique per home and day, plus a separate `:event` key) and `reports` (unique per home, kind, period). Migrations `202611150001` and `202611150002` | `alembic/versions/20261115000{1,2}_*.py` |
| Processes | `ambient` (the recommender loop, or `--once`) and `reporter` (one shot, `--period weekly|monthly`, compose profile `reports`, triggered by an external cron) | `docker-compose.yml` |

**Plan tier.** An optimizer-backed recommendation is a Plus feature under the existing `AI_PLUS_ONLY_AGENTS` rule. It is enforced in four places: the optimizer is not even run for a free home, the engine drops optimizer kinds, the API hides them, and a downgraded user's stored items answer 404.

**Event hook.** The recommender worker also looks at `home_notifications` of type `grid_outage`, `low_battery`, `high_grid_import` and `automation_alert`.

**Reporter data.** No Timescale continuous aggregates exist in this repository, so the reporter aggregates with one `get_daily` read per local day.

### Tests

Counts were taken from the collected tests of each file on 2026-11-15, and they match the counts the author reported.

| File | Tests |
|---|---|
| `test_recommender_engine.py` | 30 |
| `test_recommender_service.py` | 14 |
| `test_recommender_runner.py` | 22 |
| `test_recommender_api.py` | 10 |
| `test_ambient_narration.py` | 23 |
| `test_reporter_engine.py` | 33 |
| `test_reporter_service_api.py` | 25 |
| `test_ambient_migrations.py` | 4 |
| `test_checkpoint_metering.py` | 5 |
| **Total, no Postgres** | **166** |
| `test_ambient_postgres.py` (opt-in, needs `TEST_POSTGRES_URL`) | 2 |

On a scratch Postgres database, the two opt-in tests passed: several workers racing on one home and day, or one report period, leave exactly one run. `alembic upgrade head`, `downgrade 202611140004` and `upgrade head` again all worked, with a single head (`202611150002`).

**Mutation checks: all 32 planned mutations were run and every one was caught.** The first 29 were run by the agent that wrote the code; the last three (reporter paging cursor, metering pending-writes count, the reports unique constraint in the migration) were run afterwards, each with the original restored and checked. They cover the recommender's dedupe, same-key collapse, tier gate, cap of three, ranking, `unverified` flag and savings threshold; the runner's idempotency, free-home optimizer, per-source `try/except`, read-time tier filter, race handling, user scoping and dismiss-after-acted rule; the batch runner's per-home `try/except`, concurrency bound and stop signal; the narration grounding check, output policy and call cap; and the reporter's HTML escape, per-day-average comparison, `unverified` flag, month length, UTC-versus-IST day, idempotency, user scoping, duplicate-period race handling and CSP header. **One kill is weak:** with the paging cursor ignored the job reads the same page forever, so the test is "killed" only by hanging (a 60 s timeout in the check). A test with its own deadline would fail cleanly instead of hanging CI (4.4i).

### Checkpoint volume (4.6)

Measured with `backend/scripts/measure_checkpoint_volume.py` on the real Postgres checkpoint saver and a fake model. The workload is the **real supervisor graph** with real Forecast, Optimizer, Bill and Energy Insight agents on a synthetic 3-day home, a scripted answer model and stubbed Knowledge and Device Action agents: 9 questions on fresh threads, plus conversations of 1, 5 and 10 turns. **The question mix and the answer text (about 600 characters, no digits) are modelled, so real volume will be somewhat larger.**

| Durability | Checkpoints per question | Pending writes | Serialized bytes per question (mean / max) | Median time |
|---|---|---|---|---|
| `sync` | 13.1 | 60 | 17,898 / 45,916 | 0.29 s |
| `async` (what the supervisor uses today) | 13.1 | 60 | 17,899 / 45,918 | 0.35 s |
| `exit` | 1 | 0 | 4,815 / 12,398 | 0.115 s |

| Stored payload in Postgres | 1 turn | 5 turns | 10 turns |
|---|---|---|---|
| `async` | 38.8 KB | 171.8 KB | 339.7 KB (1,001 rows) |
| `exit` | 4.8 KB | 31.8 KB | 63.0 KB (137 rows) |

Growth is linear: about 34 KB per turn for `sync` and `async`, about 6.3 KB per turn for `exit`. Table plus index bytes were 2.34 times the payload. Projection for 1,000 homes over a month, **with the questions per home per month as an assumption, not a measurement**: at 10 questions, 0.79 GB with `async` and 0.15 GB with `exit`; at 30, 2.38 GB and 0.44 GB; at 100, 7.95 GB and 1.47 GB.

**What the numbers say.**
* **Retention:** at 30 days the storage is a few GB per 1,000 homes, so `AI_CONVERSATION_RETENTION_DAYS` stays at 30.
* **Durability:** `sync` and `async` cannot be told apart (the medians differ in opposite directions between runs, so it is noise). `exit` writes 13 times fewer checkpoints, stores 5.4 times fewer bytes and ran about 3 times faster per question locally. The supervisor graph has no interrupts and no `get_state` calls, so it needs only the final state. **Decision for you (4.6a):** switch the two `durability="async"` calls in `agents_platform/service.py` to `"exit"`. Not changed. The Device Action graph is a separate graph and should keep per-step durability, because a confirmation can pause across requests.

### Known limits of this section

| # | Limit |
|---|---|
| 4.4a | No provider batch API: the narration step sits behind the `Narrator` protocol so one plugs in later |
| 4.4b | The `acted` status is never set by anything |
| 4.4c | Reporter aggregates daily reads, not continuous aggregates |
| 4.4d | Recommendation and report retention and erasure are not called from `maintenance.py` or account deletion. The recommender worker and the reporter job purge themselves |
| 4.4e | The service timezone is used, not each home's own |
| 4.4f | Report email and PDF delivery are not built |
| 4.4g | No screen or notification for recommendations and reports: API only |
| 4.4h | The LLM polish step and how often grounding rejects it are unmeasured on a real model (Y12). It is off by default |
| 4.4i | The paging-cursor test is caught by a hang, not an assertion: give it a deadline so a regression fails cleanly |
| 4.6a | Durability decision above |
| 4.6b | The checkpoint numbers come from a synthetic workload and an assumed question rate |

Every optimizer-backed rupee figure carries `unverified: true` until the tariff tables are replaced (Y11).
