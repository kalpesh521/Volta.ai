"""
Recommender (ambient agent, tracker 4.4): at most three ranked recommendations per household per day.

    forecast + optimizer + recent history  ->  engine (pure)  ->  wording (Narrator)  ->  `recommendations` table
                                                                                       ->  /v2/assistant/recommendations

* `engine.py`     pure rules: candidates, plan-tier gate, dedupe, ranking, cap. Numbers come only from the engines.
* `signals.py`    runs the Forecast and Optimizer agents through the authorised data port, plus recent daily totals.
* `runner.py`     one household: idempotent per local day, narrates, stores items and the run marker together.
* `sources.py`    which homes are due (no run today; or a major event notification and no event run today).
* `service.py`, `repository.py`, `tables.py`, `schemas.py`   storage, the user's actions, retention.
* `acting.py`     pure: when a recorded user action fulfils a recommendation (`acted`). Signals: `ambient/acted.py`.
* the worker is `app/workers/recommender.py`; the HTTP API is `app/agents_platform/api/recommendations.py`.

Plan tiers: optimizer-backed kinds (`OPTIMIZER_KINDS`) follow `AI_PLUS_ONLY_AGENTS`. A free home does not run the
optimizer, the engine drops such items anyway, and the API hides them if the home was Plus when they were made.

Known limits (each has a tracker number, see docs/multi-agent/18):

* The wording step is synchronous: one model call per home per day when `AI_AMBIENT_LLM_ENABLED`. A provider batch API
  (about half the price, results in hours) plugs in behind the `Narrator` protocol; it is not built (4.4a).
* The tariff tables are illustrative (`verified: false`), so every rupee figure is flagged `unverified` (Y11).
* Dedupe is by advice (kind and subject), not by what the user did: a dismissed tip is not re-issued for
  `AI_RECOMMENDER_DEDUPE_DAYS`, which is the intended behaviour. "Acted" is set by the user (`POST .../acted`) or by a
  recorded confirmation or approval that matches the advice (`acting.py`); only two kinds name a device, so the other four
  are acted only by the user's own call (4.4b).
* Retention (`purge`) runs from the worker and from the platform maintenance sweep; account erasure (`erase_user`) from
  `agents_platform/erasure.py`, behind `AuthService.delete_account`, which has no public endpoint (4.4d, Y16).
* The run day is the calendar of `AI_AMBIENT_TIMEZONE`, not each home's own zone; a home with no data when its day's run
  happens waits for the next local day (4.4e).
* Forecast intervals are nominal and the optimizer treats the forecast as certain (3.5): advice is a plan, not a promise.
"""
