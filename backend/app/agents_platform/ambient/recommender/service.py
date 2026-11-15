"""
Recommendations: storage rules and the user's actions on them.

* Reads are scoped to the owner and the home; an unknown, foreign or other-home id is a 404, never a 403.
* A user's plan tier is applied again when reading: if a home was Plus when the advice was made and is Free now, the
  optimizer-backed items are hidden (and 404 by id) rather than shown.
* Status moves forward only: `new` -> `seen` -> `dismissed` or `acted`. Repeating a step is a no-op (the API is safe to
  retry); dismissing something already acted on is a conflict (409), because the user did act, and saying you acted on
  something you dismissed is one too.
* `acted` is set by the user's own words (`POST .../acted`) or by a recorded user action that matches the advice
  (`record_signal`, rules in `acting.py`). Never by a model.
* A run is stored in one transaction with its marker. Two workers racing on a home produce one run and one is dropped.
"""
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Mapping, Sequence
from datetime import timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.acted import ActedSignal
from app.agents_platform.ambient.common import HouseholdTarget, utcnow
from app.agents_platform.ambient.narration import NarratedText
from app.agents_platform.ambient.recommender.acting import facts_of, matches
from app.agents_platform.ambient.recommender.models import OPTIMIZER_KINDS, Ranked, Status
from app.agents_platform.ambient.recommender.repository import RecommendationRepository
from app.agents_platform.ambient.recommender.tables import RecommendationRow, RecommenderRun
from app.core.exceptions import AppError

logger = logging.getLogger("volta.ambient.recommender")

DEFAULT_VISIBLE = (Status.NEW.value, Status.SEEN.value)


class RecommendationNotFoundError(AppError):
    status_code = 404
    code = "recommendation_not_found"

    def __init__(self) -> None:
        super().__init__("Recommendation not found.")


class RecommendationStateError(AppError):
    status_code = 409
    code = "recommendation_state"


class RunAlreadyRecordedError(Exception):
    """Another worker stored this home's run first."""


class RecommendationService:
    def __init__(self, db: AsyncSession, *, clock=utcnow) -> None:
        self._db = db
        self._repo = RecommendationRepository(db)
        self._clock = clock

    # --- reads

    async def list(
        self,
        user_id: uuid.UUID,
        household_id: str,
        *,
        status: Status | None = None,
        include_expired: bool = False,
        limit: int = 20,
        allow_optimizer: bool = True,
    ) -> list[RecommendationRow]:
        return await self._repo.list(
            user_id,
            household_id,
            statuses=(status.value,) if status else DEFAULT_VISIBLE,
            valid_at=None if include_expired else self._clock(),
            exclude_kinds=() if allow_optimizer else tuple(k.value for k in OPTIMIZER_KINDS),
            limit=limit,
        )

    async def get(
        self, user_id: uuid.UUID, household_id: str, rec_id: uuid.UUID, *, allow_optimizer: bool = True
    ) -> RecommendationRow:
        row = await self._repo.get(user_id, household_id, rec_id)
        if row is None or (not allow_optimizer and row.kind in {k.value for k in OPTIMIZER_KINDS}):
            raise RecommendationNotFoundError()
        return row

    # --- the user's actions

    async def mark_seen(self, user_id: uuid.UUID, household_id: str, rec_id: uuid.UUID, *, allow_optimizer: bool = True) -> RecommendationRow:
        row = await self.get(user_id, household_id, rec_id, allow_optimizer=allow_optimizer)
        if row.status == Status.NEW.value:
            row.status, row.seen_at = Status.SEEN.value, self._clock()
            await self._repo.flush()
        return row

    async def dismiss(self, user_id: uuid.UUID, household_id: str, rec_id: uuid.UUID, *, allow_optimizer: bool = True) -> RecommendationRow:
        row = await self.get(user_id, household_id, rec_id, allow_optimizer=allow_optimizer)
        if row.status == Status.ACTED.value:
            raise RecommendationStateError("You already acted on this recommendation.")
        if row.status != Status.DISMISSED.value:
            row.status, row.dismissed_at = Status.DISMISSED.value, self._clock()
            await self._repo.flush()
        return row

    async def mark_acted(self, user_id: uuid.UUID, household_id: str, rec_id: uuid.UUID, *, allow_optimizer: bool = True) -> RecommendationRow:
        """The user says they followed the advice. Repeating it is a no-op; advice they dismissed cannot be acted on (409)."""
        row = await self.get(user_id, household_id, rec_id, allow_optimizer=allow_optimizer)
        if row.status == Status.DISMISSED.value:
            raise RecommendationStateError("You dismissed this recommendation.")
        if row.status != Status.ACTED.value:
            row.status, row.acted_at = Status.ACTED.value, self._clock()
            await self._repo.flush()
        return row

    async def record_signal(self, signal: ActedSignal) -> int:
        """
        A recorded user action: mark the advice it fulfils as acted. Returns how many items changed.

        Idempotent (only `new` and `seen` items move, so a repeat changes nothing) and scoped to the signal's user and
        home, so it cannot touch anyone else's advice. Matching rules: `acting.matches`. The caller's transaction commits.
        """
        now = self._clock()
        acted = 0
        for row in await self._repo.open_at(signal.user_id, signal.household_id, signal.at):
            if matches(row.kind, facts_of(row.facts_json), signal):
                row.status, row.acted_at = Status.ACTED.value, now
                acted += 1
        if acted:
            await self._repo.flush()
            logger.info("recommendations acted household=%s origin=%s count=%d", signal.household_id, signal.origin.value, acted)
        return acted

    async def on_user_acted(self, signal: ActedSignal) -> int:
        """
        `record_signal` for emitters (device confirmation, rule approval): it can never fail the user's action.

        Runs in a savepoint, so a failure here rolls back only this bookkeeping and is logged, never raised.
        """
        try:
            async with self._db.begin_nested():
                return await self.record_signal(signal)
        except Exception:  # noqa: BLE001 - marking advice as followed must not undo or fail what the user just did
            logger.exception("could not record that the user acted (household=%s)", signal.household_id)
            return 0

    # --- the runner's side

    async def has_run(self, household_id: str, run_key: str) -> bool:
        return await self._repo.has_run(household_id, run_key)

    async def recent_keys(self, household_id: str, *, days: int) -> frozenset[str]:
        if days <= 0:
            return frozenset()
        return await self._repo.recent_keys(household_id, self._clock() - timedelta(days=days))

    async def record_run(
        self,
        target: HouseholdTarget,
        run_key: str,
        items: Sequence[Ranked],
        narrated: Mapping[str, NarratedText],
        *,
        outcome: str,
    ) -> int:
        """Store the run's recommendations and its marker together. Raises `RunAlreadyRecordedError` if it already exists."""
        now = self._clock()
        rows = [
            RecommendationRow(
                user_id=target.user_id,
                household_id=target.household_id,
                run_key=run_key,
                kind=r.candidate.kind.value,
                source=r.candidate.source.value,
                rank=r.rank,
                title=r.candidate.title,
                body=narrated[r.candidate.dedupe_key].text if r.candidate.dedupe_key in narrated else r.candidate.body,
                narration=narrated[r.candidate.dedupe_key].source.value if r.candidate.dedupe_key in narrated else "deterministic",
                impact_json=json.dumps(r.candidate.impact.to_json()),
                unverified=r.candidate.impact.unverified,
                facts_json=json.dumps(r.candidate.facts, default=str),
                dedupe_key=r.candidate.dedupe_key,
                valid_from=r.candidate.valid_from.astimezone(timezone.utc),
                valid_until=r.candidate.valid_until.astimezone(timezone.utc),
                created_at=now,
            )
            for r in items
        ]
        try:
            async with self._db.begin_nested():
                await self._repo.add_many(rows)
                await self._repo.add_run(
                    RecommenderRun(
                        user_id=target.user_id,
                        household_id=target.household_id,
                        run_key=run_key,
                        outcome=outcome,
                        produced=len(rows),
                        created_at=now,
                    )
                )
        except IntegrityError as exc:
            raise RunAlreadyRecordedError(run_key) from exc
        return len(rows)

    # --- retention and erasure

    async def purge(self, retention_days: int) -> tuple[int, int]:
        """Delete what is older than the retention window. Returns (recommendations, run markers)."""
        return await self._repo.purge_before(self._clock() - timedelta(days=retention_days))

    async def erase_user(self, user_id: uuid.UUID) -> int:
        return await self._repo.delete_for_user(user_id)

