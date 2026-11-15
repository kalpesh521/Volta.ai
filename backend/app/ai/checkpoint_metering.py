"""
Checkpoint write volume (tracker 4.6).

LangGraph stores a checkpoint after every step of a graph and a batch of "pending writes" after every task, so the
volume per question depends on how many steps the supervisor takes and how large the state is. This module counts it
without changing what is stored:

* `MeteredAsyncPostgresSaver` (production): counts `put` / `put_writes` calls, pending writes and the serialized bytes
  of channel values and writes, from the rows the saver is about to insert (no second serialization). The small
  `checkpoints` JSON row is not counted; real table sizes come from SQL (see `scripts/measure_checkpoint_volume.py`).
* `MeteredInMemorySaver` (tests, the measurement script without a database): the same counters, with the bytes
  taken from a counting serializer.

Both feed the Prometheus counters in `app.core.metrics` and an optional `VolumeMeter`, which a script can snapshot
around one question. Dividing the counters by the assistant request counter gives writes and bytes per request.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from app.core.metrics import CHECKPOINT_OPERATIONS, CHECKPOINT_SERIALIZED_BYTES, CHECKPOINT_WRITES


@dataclass
class VolumeMeter:
    """In-process totals. `snapshot()` before and after a question gives that question's volume."""

    puts: int = 0
    put_writes: int = 0
    pending_writes: int = 0
    bytes_put: int = 0
    bytes_writes: int = 0

    @property
    def total_bytes(self) -> int:
        return self.bytes_put + self.bytes_writes

    def snapshot(self) -> VolumeMeter:
        return VolumeMeter(self.puts, self.put_writes, self.pending_writes, self.bytes_put, self.bytes_writes)

    def since(self, earlier: VolumeMeter) -> VolumeMeter:
        return VolumeMeter(
            self.puts - earlier.puts,
            self.put_writes - earlier.put_writes,
            self.pending_writes - earlier.pending_writes,
            self.bytes_put - earlier.bytes_put,
            self.bytes_writes - earlier.bytes_writes,
        )


def _row_bytes(rows: Sequence[tuple[Any, ...]]) -> int:
    return sum(len(item) for row in rows for item in row if isinstance(item, (bytes, bytearray)))


class _Recorder:
    """Shared bookkeeping for both savers."""

    meter: VolumeMeter | None = None

    def _count_put(self, nbytes: int) -> None:
        CHECKPOINT_OPERATIONS.labels(op="put").inc()
        CHECKPOINT_SERIALIZED_BYTES.labels(op="put").inc(nbytes)
        if self.meter is not None:
            self.meter.puts += 1
            self.meter.bytes_put += nbytes

    def _count_writes(self, n_writes: int, nbytes: int) -> None:
        CHECKPOINT_OPERATIONS.labels(op="put_writes").inc()
        CHECKPOINT_SERIALIZED_BYTES.labels(op="put_writes").inc(nbytes)
        CHECKPOINT_WRITES.inc(n_writes)
        if self.meter is not None:
            self.meter.put_writes += 1
            self.meter.pending_writes += n_writes
            self.meter.bytes_writes += nbytes


def metered_postgres_saver_class() -> type:
    """Built on first use so importing this module never needs psycopg."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    class MeteredAsyncPostgresSaver(_Recorder, AsyncPostgresSaver):
        def __init__(self, *args: Any, meter: VolumeMeter | None = None, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.meter = meter

        async def aput(self, config, checkpoint, metadata, new_versions):  # type: ignore[no-untyped-def]
            result = await super().aput(config, checkpoint, metadata, new_versions)
            # `_dump_blobs` ran inside; its bytes were added by the override below. Count the call itself here.
            self._count_put(0)
            return result

        def _dump_blobs(self, thread_id, checkpoint_ns, values, versions):  # type: ignore[no-untyped-def]
            rows = super()._dump_blobs(thread_id, checkpoint_ns, values, versions)
            nbytes = _row_bytes(rows)
            CHECKPOINT_SERIALIZED_BYTES.labels(op="put").inc(nbytes)
            if self.meter is not None:
                self.meter.bytes_put += nbytes
            return rows

        def _dump_writes(self, thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, writes):  # type: ignore[no-untyped-def]
            rows = super()._dump_writes(thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, writes)
            self._count_writes(len(rows), _row_bytes(rows))
            return rows

    return MeteredAsyncPostgresSaver


class CountingSerde(JsonPlusSerializer):
    """The default serializer, counting the bytes it produces into one bucket at a time."""

    def __init__(self, sink: _Recorder, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._sink = sink
        self.bucket = "put"

    def dumps_typed(self, obj: Any) -> tuple[str, bytes]:
        encoding, blob = super().dumps_typed(obj)
        meter = self._sink.meter
        if self.bucket == "put":
            CHECKPOINT_SERIALIZED_BYTES.labels(op="put").inc(len(blob))
            if meter is not None:
                meter.bytes_put += len(blob)
        else:
            CHECKPOINT_SERIALIZED_BYTES.labels(op="put_writes").inc(len(blob))
            if meter is not None:
                meter.bytes_writes += len(blob)
        return encoding, blob


class MeteredInMemorySaver(_Recorder, InMemorySaver):
    """`InMemorySaver` that counts like the Postgres one. For tests and the measurement script's no-database mode.

    Its byte counts include the checkpoint and metadata documents (the in-memory saver serializes those too), so they
    run a little higher than the Postgres saver's, which stores them as JSON rows outside the serializer."""

    def __init__(self, *, meter: VolumeMeter | None = None) -> None:
        super().__init__()
        self.meter = meter
        counting = CountingSerde(self)
        self.serde = counting
        self._counting = counting

    def put(self, config, checkpoint, metadata, new_versions):  # type: ignore[no-untyped-def]
        self._counting.bucket = "put"
        result = super().put(config, checkpoint, metadata, new_versions)
        self._count_put(0)
        return result

    def put_writes(self, config, writes, task_id, task_path=""):  # type: ignore[no-untyped-def]
        self._counting.bucket = "put_writes"
        try:
            super().put_writes(config, writes, task_id, task_path)
        finally:
            self._counting.bucket = "put"
        self._count_writes(len(writes), 0)  # the serializer already counted the bytes as it produced them
