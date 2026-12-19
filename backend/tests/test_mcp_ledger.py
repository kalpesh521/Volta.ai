"""
Provenance ledger and MCP rate limiter (app/mcp_server/ledger.py).

Behaviour tests run against the memory implementation always and against Redis when TEST_REDIS_URL is set:

    TEST_REDIS_URL=redis://localhost:6379/12 pytest tests/test_mcp_ledger.py
"""
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from app.agents_platform.infra.redis import KEY_PREFIX, get_redis_provider
from app.core.config import settings
from app.core.metrics import MCP_LEDGER_ERRORS
from app.mcp_server import ledger as ledger_mod
from app.mcp_server.contracts import LedgerView, Principal, Source, SourceKind, UntrustedExcerpt
from app.mcp_server.ledger import (
    MemoryProvenanceLedger,
    MemoryRateLimiter,
    RedisProvenanceLedger,
    RedisRateLimiter,
    build_ledger,
    build_rate_limiter,
    excerpt_from_json,
    excerpt_to_json,
)
from tests.redis_helpers import fresh_provider, needs_redis

IMPLS = ["memory", pytest.param("redis", marks=needs_redis)]
T0 = 1_800_000_000.0
TTL, WINDOW, CAP = 100, 50, 3


class Clock:
    def __init__(self, now: float = T0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def principal(user: uuid.UUID | None = None, home: str = "home-1", client: str = "claude-desktop") -> Principal:
    return Principal(user_id=user or USER, household_id=home, client_id=client, token_id="jti-1")


USER = uuid.UUID("11111111-2222-3333-4444-555555555555")
ALICE = principal()


def excerpt(text: str, *, ctx: str = "ctx-a", kind: SourceKind = SourceKind.KNOWLEDGE, served_at: float = T0) -> UntrustedExcerpt:
    return UntrustedExcerpt(
        source=Source(kind=kind, ref=f"doc-{text}", title=f"Manual {text}", page=3), text=text, context_id=ctx,
        served_at=served_at,
    )


def texts(items: tuple[UntrustedExcerpt, ...]) -> list[str]:
    return [e.text for e in items]


def errors(operation: str) -> float:
    return MCP_LEDGER_ERRORS.labels(operation=operation)._value.get()


@asynccontextmanager
async def make_ledger(
    impl: str, clock: Clock, *, ttl: int = TTL, window: int = WINDOW, cap: int = CAP
) -> AsyncIterator[MemoryProvenanceLedger | RedisProvenanceLedger]:
    sizing = {"context_ttl_seconds": ttl, "window_seconds": window, "max_excerpts": cap, "clock": clock}
    if impl == "memory":
        yield MemoryProvenanceLedger(**sizing)
        return
    async with fresh_provider() as provider:
        yield RedisProvenanceLedger(provider, **sizing)


@asynccontextmanager
async def make_limiter(impl: str, clock: Clock, limit: int) -> AsyncIterator[MemoryRateLimiter | RedisRateLimiter]:
    if impl == "memory":
        yield MemoryRateLimiter(limit_per_minute=limit, clock=clock)
        return
    async with fresh_provider() as provider:
        yield RedisRateLimiter(provider, limit_per_minute=limit, clock=clock)


class NoClientProvider:
    """Redis in its cooldown: `client()` gives None."""

    def __init__(self) -> None:
        self.marked_down = 0

    async def client(self) -> None:
        return None

    def mark_down(self) -> None:
        self.marked_down += 1


class _BrokenPipeline:
    def __getattr__(self, name: str):
        if name == "execute":
            async def execute() -> list[object]:
                raise ConnectionError("redis went away")
            return execute
        return lambda *args, **kwargs: self


class _BrokenClient:
    def pipeline(self, transaction: bool = True) -> _BrokenPipeline:
        return _BrokenPipeline()


class BrokenProvider(NoClientProvider):
    """A client whose commands raise."""

    async def client(self) -> _BrokenClient:  # type: ignore[override]
        return _BrokenClient()


# --- Ledger behaviour (memory and Redis) ------------------------------------------------------------------------


@pytest.mark.parametrize("impl", IMPLS)
async def test_round_trip_returns_context_and_recent_newest_first(impl: str) -> None:
    clock = Clock()
    async with make_ledger(impl, clock) as led:
        await led.record(ALICE, "ctx-a", [excerpt("one"), excerpt("two")])
        clock.advance(1)
        await led.record(ALICE, "ctx-a", [excerpt("three")])
        view = await led.recall(ALICE, "ctx-a")
    assert view.complete is True
    assert texts(view.context) == ["three", "two", "one"]
    assert texts(view.recent) == ["three", "two", "one"]
    assert view.context[2] == excerpt("one")  # every field survives storage


@pytest.mark.parametrize("impl", IMPLS)
async def test_context_isolation_but_window_catches_other_context(impl: str) -> None:
    clock = Clock()
    async with make_ledger(impl, clock) as led:
        await led.record(ALICE, "ctx-a", [excerpt("poison")])
        other = await led.recall(ALICE, "ctx-b")
        same = await led.recall(ALICE, "ctx-a")
    assert other.context == ()
    assert texts(other.recent) == ["poison"]  # the client switched context ids: the window still sees the read
    assert texts(same.context) == ["poison"]


@pytest.mark.parametrize("impl", IMPLS)
async def test_empty_record_is_a_no_op(impl: str) -> None:
    async with make_ledger(impl, Clock()) as led:
        await led.record(ALICE, "ctx-a", [])
        view = await led.recall(ALICE, "ctx-a")
    assert view == LedgerView(complete=True)


@pytest.mark.parametrize("impl", IMPLS)
async def test_window_and_context_expire_by_clock(impl: str) -> None:
    clock = Clock()
    async with make_ledger(impl, clock) as led:
        await led.record(ALICE, "ctx-a", [excerpt("old")])
        clock.advance(WINDOW - 1)
        just_inside = await led.recall(ALICE, "ctx-a")
        clock.advance(1)  # exactly WINDOW after the record
        window_gone = await led.recall(ALICE, "ctx-a")
        clock.advance(TTL - WINDOW - 1)
        ctx_inside = await led.recall(ALICE, "ctx-a")
        clock.advance(1)  # exactly TTL after the record
        all_gone = await led.recall(ALICE, "ctx-a")
    assert texts(just_inside.recent) == ["old"] and texts(just_inside.context) == ["old"]
    assert window_gone.recent == () and texts(window_gone.context) == ["old"]
    assert texts(ctx_inside.context) == ["old"]
    assert all_gone.context == () and all_gone.recent == () and all_gone.complete


@pytest.mark.parametrize("impl", IMPLS)
async def test_old_entries_expire_while_newer_ones_in_same_context_stay(impl: str) -> None:
    clock = Clock()
    async with make_ledger(impl, clock, cap=10) as led:
        await led.record(ALICE, "ctx-a", [excerpt("first")])
        clock.advance(TTL - 10)
        await led.record(ALICE, "ctx-a", [excerpt("second")])  # refreshes the key, not the first entry
        clock.advance(10)
        view = await led.recall(ALICE, "ctx-a")
    assert texts(view.context) == ["second"]
    assert texts(view.recent) == ["second"]


@pytest.mark.parametrize("impl", IMPLS)
async def test_expiry_uses_record_time_not_caller_served_at(impl: str) -> None:
    async with make_ledger(impl, Clock()) as led:
        await led.record(ALICE, "ctx-a", [excerpt("stale-stamp", served_at=0.0)])
        view = await led.recall(ALICE, "ctx-a")
    assert texts(view.context) == ["stale-stamp"]
    assert texts(view.recent) == ["stale-stamp"]


@pytest.mark.parametrize("impl", IMPLS)
async def test_cap_keeps_newest_across_calls(impl: str) -> None:
    clock = Clock()
    async with make_ledger(impl, clock) as led:
        for name in ["a", "b", "c", "d", "e"]:
            await led.record(ALICE, "ctx-a", [excerpt(name)])
            clock.advance(1)
        view = await led.recall(ALICE, "ctx-a")
    assert texts(view.context) == ["e", "d", "c"]
    assert texts(view.recent) == ["e", "d", "c"]


@pytest.mark.parametrize("impl", IMPLS)
async def test_cap_keeps_newest_within_one_batch(impl: str) -> None:
    async with make_ledger(impl, Clock()) as led:
        await led.record(ALICE, "ctx-a", [excerpt(n) for n in ["a", "b", "c", "d", "e"]])
        view = await led.recall(ALICE, "ctx-a")
    assert texts(view.context) == ["e", "d", "c"]
    assert texts(view.recent) == ["e", "d", "c"]


@pytest.mark.parametrize("impl", IMPLS)
@pytest.mark.parametrize(
    "intruder",
    [
        principal(user=uuid.UUID("99999999-2222-3333-4444-555555555555")),
        principal(home="home-2"),
        principal(client="installer-agent"),
    ],
    ids=["other-user", "other-home", "other-client"],
)
async def test_principals_are_isolated(impl: str, intruder: Principal) -> None:
    async with make_ledger(impl, Clock()) as led:
        await led.record(ALICE, "ctx-a", [excerpt("secret")])
        theirs = await led.recall(intruder, "ctx-a")
        mine = await led.recall(ALICE, "ctx-a")
    assert theirs == LedgerView(complete=True)
    assert texts(mine.context) == ["secret"]


@pytest.mark.parametrize("impl", IMPLS)
async def test_every_source_kind_survives_storage(impl: str) -> None:
    items = [excerpt(kind.value, kind=kind) for kind in SourceKind]
    async with make_ledger(impl, Clock(), cap=10) as led:
        await led.record(ALICE, "ctx-a", items)
        view = await led.recall(ALICE, "ctx-a")
    assert list(view.context) == list(reversed(items))


@pytest.mark.parametrize("impl", IMPLS)
async def test_concurrent_records_are_all_kept_up_to_cap(impl: str) -> None:
    async with make_ledger(impl, Clock(), cap=50) as led:
        await asyncio.gather(*(led.record(ALICE, "ctx-a", [excerpt(f"e{i}")]) for i in range(40)))
        view = await led.recall(ALICE, "ctx-a")
    assert sorted(texts(view.context)) == sorted(f"e{i}" for i in range(40))
    assert len(view.recent) == 40


# --- Fail closed ----------------------------------------------------------------------------------------------------


def _redis_ledger(provider: object) -> RedisProvenanceLedger:
    return RedisProvenanceLedger(provider, context_ttl_seconds=TTL, window_seconds=WINDOW, max_excerpts=CAP)  # type: ignore[arg-type]


async def test_recall_fails_closed_when_redis_is_in_cooldown() -> None:
    provider = NoClientProvider()
    before = errors("recall")
    view = await _redis_ledger(provider).recall(ALICE, "ctx-a")
    assert view == LedgerView(context=(), recent=(), complete=False)
    assert errors("recall") == before + 1


async def test_recall_fails_closed_and_marks_down_when_a_command_raises() -> None:
    provider = BrokenProvider()
    before = errors("recall")
    view = await _redis_ledger(provider).recall(ALICE, "ctx-a")
    assert view.complete is False and view.context == () and view.recent == ()
    assert errors("recall") == before + 1
    assert provider.marked_down == 1


@pytest.mark.parametrize("provider_cls", [NoClientProvider, BrokenProvider])
async def test_record_failure_is_counted_and_never_raises(provider_cls: type[NoClientProvider]) -> None:
    provider = provider_cls()
    before = errors("record")
    await _redis_ledger(provider).record(ALICE, "ctx-a", [excerpt("x")])
    assert errors("record") == before + 1
    assert provider.marked_down == (1 if provider_cls is BrokenProvider else 0)


async def test_record_of_nothing_does_not_touch_redis() -> None:
    provider = NoClientProvider()
    before = errors("record")
    await _redis_ledger(provider).record(ALICE, "ctx-a", [])
    assert errors("record") == before


# --- Storage format and keys ------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", list(SourceKind))
def test_excerpt_json_round_trip(kind: SourceKind) -> None:
    item = excerpt("text", kind=kind)
    assert excerpt_from_json(excerpt_to_json(item)) == item
    no_page = UntrustedExcerpt(source=Source(kind=kind, ref="r"), text="t", context_id="c", served_at=1.5)
    assert excerpt_from_json(excerpt_to_json(no_page)) == no_page


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        "null",
        json.dumps({"kind": "email", "ref": "r", "text": "t", "context_id": "c", "served_at": 1}),
        json.dumps({"kind": "knowledge", "ref": "r", "text": "t", "context_id": "c"}),
        json.dumps({"kind": "knowledge", "ref": 5, "text": "t", "context_id": "c", "served_at": 1}),
        json.dumps({"kind": "knowledge", "ref": "r", "text": "t", "context_id": "c", "served_at": "1"}),
        json.dumps({"kind": "knowledge", "ref": "r", "text": "t", "context_id": "c", "served_at": 1, "page": "2"}),
    ],
    ids=["garbage", "list", "null", "unknown-kind", "no-served-at", "bad-ref", "bad-served-at", "bad-page"],
)
def test_malformed_json_gives_none(raw: str) -> None:
    assert excerpt_from_json(raw) is None


def test_stored_entry_without_record_time_is_skipped() -> None:
    assert ledger_mod._live([excerpt_to_json(excerpt("x"))], now=T0, ttl=TTL) == ()


@needs_redis
async def test_redis_malformed_entries_are_skipped() -> None:
    clock = Clock()
    async with fresh_provider() as provider:
        led = RedisProvenanceLedger(provider, context_ttl_seconds=TTL, window_seconds=WINDOW, max_excerpts=10, clock=clock)
        await led.record(ALICE, "ctx-a", [excerpt("good")])
        client = await provider.client()
        assert client is not None
        await client.lpush(ledger_mod._context_key(ALICE, "ctx-a"), "{broken", json.dumps({"kind": "email"}))
        await client.zadd(ledger_mod._window_key(ALICE), {"{broken": T0})
        view = await led.recall(ALICE, "ctx-a")
    assert view.complete is True
    assert texts(view.context) == ["good"]
    assert texts(view.recent) == ["good"]


@needs_redis
async def test_redis_keys_are_hashed_and_namespaced() -> None:
    who = principal(user=uuid.UUID("abcdefab-0000-0000-0000-000000000042"), home="home-sekret", client="client-sekret")
    async with fresh_provider() as provider:
        led = RedisProvenanceLedger(provider, context_ttl_seconds=TTL, window_seconds=WINDOW, max_excerpts=CAP)
        await led.record(who, "ctx-sekret", [excerpt("x")])
        await RedisRateLimiter(provider, limit_per_minute=5).allow(who)
        client = await provider.client()
        assert client is not None
        keys = [k async for k in client.scan_iter("*")]
        ttls = [await client.ttl(k) for k in keys]
    assert len(keys) == 3
    for key in keys:
        assert key.startswith(KEY_PREFIX + "mcp:")
        for raw in (str(who.user_id), "abcdefab", "home-sekret", "client-sekret", "ctx-sekret"):
            assert raw not in key
    assert all(ttl > 0 for ttl in ttls)


# --- Memory bounds ------------------------------------------------------------------------------------------------


async def test_memory_ledger_evicts_expired_keys_on_access() -> None:
    clock = Clock()
    led = MemoryProvenanceLedger(context_ttl_seconds=TTL, window_seconds=WINDOW, max_excerpts=CAP, clock=clock)
    for i in range(5):
        await led.record(principal(client=f"c{i}"), f"ctx-{i}", [excerpt("x")])
    assert led.tracked_keys() == (5, 5)
    clock.advance(TTL)
    await led.record(ALICE, "ctx-new", [excerpt("y")])
    assert led.tracked_keys() == (1, 1)


async def test_memory_ledger_caps_tracked_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ledger_mod, "MAX_TRACKED_KEYS", 3)
    led = MemoryProvenanceLedger(context_ttl_seconds=TTL, window_seconds=WINDOW, max_excerpts=CAP, clock=Clock())
    for i in range(5):
        await led.record(ALICE, f"ctx-{i}", [excerpt(f"e{i}")])
    assert led.tracked_keys() == (3, 1)
    assert (await led.recall(ALICE, "ctx-0")).context == ()  # oldest evicted
    assert texts((await led.recall(ALICE, "ctx-4")).context) == ["e4"]


@pytest.mark.parametrize("bad", [{"context_ttl_seconds": 0}, {"window_seconds": 0}, {"max_excerpts": 0}])
def test_ledger_rejects_non_positive_sizing(bad: dict[str, int]) -> None:
    sizing = {"context_ttl_seconds": TTL, "window_seconds": WINDOW, "max_excerpts": CAP, **bad}
    with pytest.raises(ValueError):
        MemoryProvenanceLedger(**sizing)
    with pytest.raises(ValueError):
        RedisProvenanceLedger(NoClientProvider(), **sizing)  # type: ignore[arg-type]


# --- Rate limiter ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("impl", IMPLS)
async def test_rate_limit_allows_up_to_limit_then_denies_then_resets(impl: str) -> None:
    clock = Clock(T0 - T0 % 60)  # start of a minute
    async with make_limiter(impl, clock, 3) as limiter:
        first = [await limiter.allow(ALICE) for _ in range(4)]
        other = await limiter.allow(principal(client="installer-agent"))
        clock.advance(59)
        still_denied = await limiter.allow(ALICE)
        clock.advance(1)
        next_minute = [await limiter.allow(ALICE) for _ in range(4)]
    assert first == [True, True, True, False]
    assert other is True
    assert still_denied is False
    assert next_minute == [True, True, True, False]


@pytest.mark.parametrize("impl", IMPLS)
@pytest.mark.parametrize("limit", [0, -1])
async def test_rate_limit_non_positive_means_unlimited(impl: str, limit: int) -> None:
    async with make_limiter(impl, Clock(), limit) as limiter:
        results = [await limiter.allow(ALICE) for _ in range(200)]
    assert all(results)


@pytest.mark.parametrize("provider_cls", [NoClientProvider, BrokenProvider])
async def test_rate_limit_fails_open(provider_cls: type[NoClientProvider]) -> None:
    provider = provider_cls()
    limiter = RedisRateLimiter(provider, limit_per_minute=1)  # type: ignore[arg-type]
    before = errors("rate_limit")
    assert [await limiter.allow(ALICE) for _ in range(3)] == [True, True, True]
    assert errors("rate_limit") == before + 3
    assert provider.marked_down == (3 if provider_cls is BrokenProvider else 0)


async def test_memory_rate_limiter_sweeps_old_buckets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ledger_mod, "MAX_TRACKED_KEYS", 3)
    clock = Clock(T0 - T0 % 60)
    limiter = MemoryRateLimiter(limit_per_minute=1, clock=clock)
    for i in range(3):
        await limiter.allow(principal(client=f"c{i}"))
    clock.advance(60)
    assert await limiter.allow(principal(client="c-new")) is True
    assert len(limiter._counts) == 1
    for i in range(5):
        await limiter.allow(principal(client=f"d{i}"))
    assert len(limiter._counts) <= 3


# --- Factories ----------------------------------------------------------------------------------------------------


def test_factories_pick_memory() -> None:
    cfg = settings.model_copy(
        update={
            "MCP_STORE": "memory",
            "MCP_LEDGER_CONTEXT_TTL_SECONDS": 11,
            "MCP_PRINCIPAL_WINDOW_SECONDS": 7,
            "MCP_LEDGER_MAX_EXCERPTS": 5,
            "MCP_RATE_LIMIT_PER_MINUTE": 9,
        }
    )
    led = build_ledger(cfg)
    limiter = build_rate_limiter(cfg)
    assert isinstance(led, MemoryProvenanceLedger)
    assert (led._ttl, led._window, led._max) == (11, 7, 5)
    assert isinstance(limiter, MemoryRateLimiter) and limiter._limit == 9


def test_factories_pick_redis_with_given_or_shared_provider() -> None:
    cfg = settings.model_copy(update={"MCP_STORE": "redis", "MCP_LEDGER_MAX_EXCERPTS": 4, "MCP_RATE_LIMIT_PER_MINUTE": 8})
    provider = NoClientProvider()
    led = build_ledger(cfg, provider)  # type: ignore[arg-type]
    limiter = build_rate_limiter(cfg, provider)  # type: ignore[arg-type]
    assert isinstance(led, RedisProvenanceLedger) and led._provider is provider and led._max == 4
    assert isinstance(limiter, RedisRateLimiter) and limiter._provider is provider and limiter._limit == 8
    shared = build_ledger(cfg)
    assert isinstance(shared, RedisProvenanceLedger) and shared._provider is get_redis_provider()
    assert build_rate_limiter(cfg)._provider is get_redis_provider()  # type: ignore[attr-defined]
