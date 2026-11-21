# 21. Semantic answer cache for repeated knowledge questions

Status (2026-11-21): built, tested and mutation-checked; **off by default** (`AI_SEMANTIC_CACHE_ENABLED=false`). No real
model or embedding call was made to build or measure it: every number below comes from the local hashing embedder and
fake models. Turning it on for real traffic needs the measurement in §6 first.

Code: `backend/app/agents_platform/cache/` (policy, keys, similarity, store, service, request, evaluate). Wired at four
call sites: `build_platform` (the process cache), `SupervisorService._build` (one `RequestCache` per request, in the graph
runtime context), the `synthesize` node (lookup before the answer-model call, candidate after it) and
`SupervisorService._finish` (`meta.cache`, then commit). Erasure: `UserDataEraser(semantic_cache=...)`, passed by the
auth module through `cache_for_erasure`.

## 1. What it saves, and what it does not

A hit skips the **answer-model call** of a knowledge question: the most expensive call of the request (about 1,000 to
2,000 tokens). It does not skip classification (rules decide almost every knowledge question at no cost; a router-model
call, when one happens, still happens), nor retrieval: the lookup deliberately runs *after* the Knowledge agent has
retrieved, because the retrieved evidence is part of the key (§3). With a remote embedder configured, a lookup adds one
embedding call (cheap next to a chat call).

## 2. What is cached and what never is

A request is eligible only when all of these hold (`cache/policy.py`, `lookup_skip_reason`; the metric reason in brackets):

| Rule | Why |
|---|---|
| First attempt, not a regeneration (`regeneration`) | a regeneration exists because the gate rejected an answer: the model must write it |
| Input guard decided `allow`, not untrusted (`guard`) | grey-zone input gets plain facts only; a blocked one never reaches here |
| No masked personal data in the question (`personal_data`) | the answer is about that value; its guard tokens belong to one request |
| Plan is exactly one Knowledge call, every intent is `document` (`not_knowledge_only`) | energy, planning, device, memory and automation plans are never cached |
| No device command offered beside the question (`command`) | |
| No saved memory in the prompt (`memory`) | the answer is about what the user told us |
| The Knowledge result is `ok`, not partial (`partial`) | a failed tool means incomplete evidence |
| No live data: not live advice, no telemetry, no data time, and every fact section is in the allow-list `household`, `knowledge`, `preferences` (`live_data`) | an allow-list, so a future fact section is uncacheable until someone decides otherwise |
| No digit in the question (`has_numbers`) | embeddings barely see numbers: "5 kW" and "3 kW" look alike |
| The question embeds to a non-zero vector (`no_embedding`) | e.g. Devanagari through the local hasher |

And a candidate is stored only when the finished request shows the model's own answer survived (`store_skip_reason`):
model-written (`not_model_written`), no deterministic, partial (deadline) or refused replacement (`fallback`), no output
policy violation (`output_policy`), grounding ran and found every number (`ungrounded`; with `AI_GROUNDING_MODE=off`
nothing is stored), the guard did not change its mind in the graph, not written by the fallback model
(`fallback_model`), and no personal data of any class nor a guard placeholder in the answer text (`personal_data`).

**Never cached, by construction:** anything with live energy numbers, any answer that merges an energy or planning agent,
device actions, saved memory, automation drafts, deterministic answers (refusals, knowledge gaps, fallbacks), partial
(deadline) answers.

A hit is not trusted blindly. The cached text goes through the same output gate (claims and unsafe advice, then grounding
against *this* request's facts) and the same `finalize` (citations and freshness stamp from this request's results,
personal-data redaction) as a fresh answer. It counts as attempt 1, so if the gate rejects it the regeneration goes to the
model, not back to the cache.

## 3. Keys and invalidation

The key has an exact part and a similarity part. Similarity is compared only inside one exact scope.

Exact (`cache/keys.py`, `CacheScope`):

| Field | Value |
|---|---|
| user | the asking user's id (the store's partition) |
| evidence | sha256 of the intents, the facts the model is shown (household profile, retrieved passages, latest bill), analytics and the freshness status; retrieval **scores dropped and passages sorted**, because they depend on the question's wording |
| prompt version | `ResolvedPrompts.answer_version` (so a canary arm and the control never share) |
| answer model | `provider:model` of `LLMRole.ANSWER` from settings |
| embedding model | vectors of different models are not comparable |
| script | the writing system of the question (`latin`, `devanagari`, ...), so a Hindi question never gets the English answer |

**Why the user is always in the key.** The task asked for "the user for private documents, shared otherwise". Reading the
code showed that the Knowledge plan always loads the household profile (`Intent.DOCUMENT` plans `HOUSEHOLD_PROFILE` with
the hardware, grid-contract and billing details: location, sizes, sanctioned load, average bill) and the user's latest
bill, and retrieved passages carry no private/shared marker. Every knowledge answer is therefore personal, and sharing one
across users would need either identical households or a new passage-scope field plus a profile-free prompt. Per-user
scope makes "user A never gets user B's answer" true without relying on anything else (SC1).

**Invalidation needs no counter.** Because the lookup runs after retrieval, a document that is uploaded and now ranks,
deleted, re-embedded with different text, or a changed home profile or new bill, changes the evidence fingerprint, and the
old entry is simply never matched again (tests: `test_a_change_in_the_evidence_invalidates_the_entry`, and over HTTP an
uploaded addendum). A per-scope generation counter would invalidate a user's entries on every document change, including
documents no answer used, and would rely on every knowledge write path remembering to bump it. Orphaned entries expire by
TTL (SC3).

Similarity: cosine between the masked questions' embeddings, at least `AI_SEMANTIC_CACHE_SIMILARITY` (default 0.9),
plus a **meaning-flip guard**: two questions that differ by a word such as on/off, minimum/maximum, not, before/after,
import/export, day/night never match, however close their vectors (`policy.CONTRAST_WORDS`). Embeddings, hashed or real,
put such minimal pairs very close together; the threshold alone cannot separate them.

## 4. Storage, bounds, failure

* Store follows `AI_PLATFORM_STORE`: `memory` (per process, tests and single-process deployments) or `redis` (shared).
  Redis keys: `volta:ai:semcache:{user}:scopes` (HASH scope digest → JSON list of entries, vectors as base64 float32) and
  `volta:ai:semcache:{user}:recency` (ZSET scope digest → last use).
* Bounds: every entry expires `AI_SEMANTIC_CACHE_TTL_SECONDS` (default 1 day) after it was written; at most
  `AI_SEMANTIC_CACHE_MAX_ENTRIES_PER_SCOPE` (8) entries per scope and `AI_SEMANTIC_CACHE_MAX_SCOPES_PER_USER` (64) scopes per
  user, least recently used evicted; the memory store also keeps at most `AI_SEMANTIC_CACHE_MAX_USERS` (10,000) users.
  Redis keys expire with the TTL after the user's last write.
* Fail open: an unreachable store, a failing or slow embedder or store (1.5 s budget per call), a corrupt entry, anything
  unexpected in the request wrapper: a miss, counted as `outcome="error"`, never an error for the user.
* Request flow: the cache sits inside the graph, so the conversation lock, the budget hold and settle, the deadline and the
  partial-answer path are unchanged. A hit records no model call, so it is charged **zero tokens** (the router call, if any,
  is still charged). The model kill switch and a spent budget switch the cache off for that request too (a cached answer is
  a model answer).

Response: on a hit `meta.cache = {hit, similarity, model, tokens_saved}`, `meta.llm_used=false`, `meta.usage` zero, fresh
`request_id` and latency, citations (`sources`) from this request's retrieval. `meta.cache` is `null` otherwise.

Metrics: `volta_semantic_cache_lookups_total{outcome=hit|miss|skip|error, reason}`,
`volta_semantic_cache_writes_total{outcome=stored|skipped|error, reason}`, `volta_semantic_cache_tokens_saved_total`
(estimate: the tokens the cached answer's original call used).

## 5. Configuration and privacy

| Setting | Default | |
|---|---|---|
| `AI_SEMANTIC_CACHE_ENABLED` | `false` | off: `platform.semantic_cache` is None and nothing in a request changes |
| `AI_SEMANTIC_CACHE_SIMILARITY` | `0.9` | 0.5 to 1.0; preflight warns below 0.85 |
| `AI_SEMANTIC_CACHE_TTL_SECONDS` | `86400` | ≥ 60 |
| `AI_SEMANTIC_CACHE_MAX_ENTRIES_PER_SCOPE` | `8` | |
| `AI_SEMANTIC_CACHE_MAX_SCOPES_PER_USER` | `64` | |
| `AI_SEMANTIC_CACHE_MAX_USERS` | `10000` | memory store only |
| flag `ai.cache.semantic.enabled` | on | runtime kill switch (`PUT /v2/assistant/admin/flags/ai.cache.semantic.enabled`) |

Preflight check `cache.semantic` reports off/on, and warns when grounding is off (nothing would be stored), the threshold
is below 0.85, or the store is per-process in production.

Privacy: only masked text is stored (the guard's masked question, which by rule holds no masked value; the model's answer,
which by rule holds no detectable personal data of any class); entries are partitioned by user; account erasure deletes the
user's partition first, outside the database transaction and before any row, like the checkpoints, so a store outage makes
the erasure fail and be retried rather than silently keep data. With the cache switched off but a Redis platform store,
erasure still deletes any entries left from when it was on.

## 6. Measuring

### Offline, now (no model calls)

    cd backend && PYTHONPATH=. ./venv/bin/python -m app.agents_platform.cache.evaluate [--threshold 0.9] [--json]

39 hand-labelled pairs (`cache/eval_pairs.json`): 16 paraphrases (must hit), 11 different questions, 4 minimal pairs,
2 numbers cases and 6 different-scope cases (must miss). Each pair runs through the real `SemanticCache` (store a, look up
b). Exit status 1 on any false hit. Result with the local hashing embedder (2026-11-21):

| threshold | precision | recall | false hits |
|---|---|---|---|
| 0.80 | 0.75 | 0.375 | 2 |
| 0.85 | 1.0 | 0.25 | 0 |
| **0.90 (default)** | **1.0** | **0.188** (3 of 16) | **0** |
| 0.95 | 1.0 | 0.125 | 0 |

The hasher measures word overlap, so it only matches near-identical wording (case, punctuation, word order): safe, but it
will save little. Without the meaning-flip guard one minimal pair ("while the inverter is on / off", similarity 0.91) was a
false hit at 0.9; with it there is none down to 0.85.

### With a real embedding model later (embedding calls only, zero chat calls)

    cd backend && AI_EMBEDDING_PROVIDER=openrouter AI_EMBEDDING_MODEL=<model> AI_EMBEDDING_DIMENSIONS=<n> \
      PYTHONPATH=. ./venv/bin/python -m app.agents_platform.cache.evaluate --embedder configured --json

About 75 short embedding calls, no chat call. Pick the lowest threshold with **zero false hits** on this set, then add a
margin (real embedders usually put paraphrases at 0.85 to 0.95 and minimal pairs above 0.9, which is why the meaning-flip
guard exists). Extend `eval_pairs.json` with every false hit you find.

### With real traffic

1. Turn it on with the counters only: watch `volta_semantic_cache_lookups_total` by reason (how many knowledge requests are
   eligible at all) and the hit rate, and `volta_semantic_cache_tokens_saved_total` against `volta_llm_tokens_total`.
2. Precision on real traffic: sample hits (the `request_id` of a response with `meta.cache`) and have a person, or the
   offline judge, compare the cached answer with a fresh one for the new question. Any wrong hit is a new pair for the set.
3. History, when on (decision Y10), stores the masked question of a hit like any other, so paired questions can be
   reconstructed offline.

## 7. Known limits

| # | Limit | Follow-up |
|---|---|---|
| SC1 | Never shared across users, even for shared manuals, because the knowledge prompt always carries the household profile and bill (§3). Cross-user reuse would need a passage scope marker in retrieval and a profile-free prompt variant. | product decision; then a `shared` scope mode |
| SC2 | Retrieval (and its query embedding) still runs on a hit; only the answer call is saved. A pre-retrieval lookup would need a document-set counter and would lose the exact-evidence guarantee. | measure the share of cost first |
| SC3 | Entries whose evidence is gone (a deleted private document) are unreachable but stay until their TTL (1 day) or account erasure. | optional: erase the user's partition on a private-document delete |
| SC4 | The local hasher's recall is low (3 of 16 paraphrases at 0.9). Real savings need a real embedder and the §6 measurement. | C-track (real calls, needs permission) |
| SC5 | The answer-model key is the configured model. With model routing (doc 20) on, entries are shared across the tiers one user's requests are routed to; the actual model is recorded in the entry and shown in `meta.cache.model`. | key on the routed tier once routing exposes it before the call |
| SC6 | The script key cannot tell English from romanised Hindi ("net metering kya hai"): both are Latin. A multilingual real embedder may match them. | add a language detector when Hinglish traffic is measured |
| SC7 | The meaning-flip guard is a word list: a flip by a word not on it ("summer" is, "monsoon" is not) relies on the threshold. | extend from measured false hits |
| SC8 | Redis read-modify-write per scope is not atomic: two simultaneous writes may lose one entry (a later miss, never a wrong hit). | none needed |
| SC9 | The fallback-model check compares names by substring; a provider that renames the model in its response could store a fallback answer under the primary key. It still passed every gate. | revisit with routing |
| SC10 | Questions with digits are never cached, which also excludes harmless ones ("fault code E21 meaning"). | a fault-code exact-match key if traffic shows demand |
