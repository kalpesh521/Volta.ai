"""
Reporter (ambient batch agent, tracker 4.4): a weekly and a monthly report per household.

    daily totals (this period, previous period)  ->  engine (pure)  ->  wording (Narrator)  ->  `reports` table
    bill estimate (Bill & Tariff engine)                                                   ->  /v2/assistant/reports

* `periods.py`   pure period boundaries: ISO weeks (Mon-Sun) and calendar months, cut at local midnight.
* `engine.py`    pure: totals, peak day, comparison, at most three insights, warnings, deterministic narrative.
* `bill.py`      the bill estimate through the Bill & Tariff engine (the `unverified` flag is carried over).
* `render.py`    HTML (everything escaped, no scripts or external resources) and plain text.
* `runner.py`    one home and period: idempotent, narrates, renders, stores. `service.py` etc: storage and retention.
* the entry point is `python -m app.workers.reporter --period weekly|monthly`, run by an external scheduler (cron).

History source: this repository has no Timescale continuous aggregates, so the Reporter reads one `get_daily` per local
day through the existing energy service and sums in Python (see `ambient/history.py`).

Known limits (each has a tracker number, see docs/multi-agent/18):

* Email delivery is built (`notify.py`, doc 22): a newly generated report is emailed to its owner unless they opted out. PDF is not built (4.4f).
* The wording step is synchronous, one model call per report when `AI_AMBIENT_LLM_ENABLED`; a provider batch API plugs
  in behind the `Narrator` protocol and is not built (4.4a).
* Per-day reads instead of continuous aggregates: a monthly report is up to 62 daily range queries per home (4.4c).
* Without Timescale the in-memory store keeps about two days, so past periods report `no_data` (not an error).
* The bill estimate prices measured import and export on the tariff in force on the period's last day; the tables are
  illustrative (`verified: false`, Y11). Net-metering banking across months is not modelled.
* Retention (`purge`) runs at the end of each reporter run and from the platform maintenance sweep; `erase_user` is called
  by `agents_platform/erasure.py` (4.4d). Periods use the service's zone, not each home's own (4.4e).
"""
