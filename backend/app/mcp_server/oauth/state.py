"""
Short-lived OAuth state: consent requests waiting for the user, and authorization codes waiting for the client.

Both live in `MCP_STORE` (Redis in production, so any replica can serve the consent page and the token endpoint; memory
for a single developer process), with a TTL. Every operation that must happen at most once is atomic:

* `take_code` reads and deletes a code in one step (Lua), so a code can be exchanged once even under a race.
* `claim_request` binds a consent request to the first user who opens it (SET NX); anyone else gets "not found".
* `consume_request` reads and deletes a request and leaves a "decided" marker in one step (Lua), so approve and deny
  cannot both win and a second decision is reported as a conflict rather than as unknown.

Codes are keyed by the SHA-256 of the code, never the code itself. Every failure to reach Redis raises
`StoreUnavailableError`; callers turn that into a "temporarily unavailable" answer, never into success.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import Protocol, TypeVar

from redis.asyncio import Redis

from app.agents_platform.infra.redis import KEY_PREFIX, RedisProvider, get_redis_provider
from app.core.config import Settings
from app.mcp_server.contracts import StoreUnavailableError

logger = logging.getLogger("volta.mcp.oauth")

_PREFIX = f"{KEY_PREFIX}mcp:oauth:"
MEMORY_MAX_ENTRIES = 10_000
T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class PendingAuthorization:
    """A validated /authorize request, waiting for the user's decision on the consent page."""

    request_id: str
    client_id: str
    redirect_uri: str
    redirect_uri_provided_explicitly: bool
    code_challenge: str
    scopes: tuple[str, ...]
    state: str | None
    resource: str
    expires_at: float


@dataclass(frozen=True, slots=True)
class IssuedCode:
    """What an authorization code stands for. The code itself is not stored."""

    client_id: str
    redirect_uri: str
    redirect_uri_provided_explicitly: bool
    code_challenge: str
    scopes: tuple[str, ...]
    resource: str
    user_id: str
    household_id: str
    expires_at: float


def _dump(value: PendingAuthorization | IssuedCode) -> str:
    return json.dumps(asdict(value), separators=(",", ":"))


def _load_request(raw: str | None) -> PendingAuthorization | None:
    if raw is None:
        return None
    data = json.loads(raw)
    return PendingAuthorization(**{**data, "scopes": tuple(data["scopes"])})


def _load_code(raw: str | None) -> IssuedCode | None:
    if raw is None:
        return None
    data = json.loads(raw)
    return IssuedCode(**{**data, "scopes": tuple(data["scopes"])})


class OAuthStateStore(Protocol):
    async def save_request(self, request: PendingAuthorization) -> None: ...

    async def load_request(self, request_id: str) -> PendingAuthorization | None: ...

    async def claim_request(self, request_id: str, user_id: str) -> bool:
        """True when the request is (now, or already) bound to `user_id`; False when another user holds it."""

    async def consume_request(self, request_id: str) -> PendingAuthorization | None:
        """Remove and return the request, marking it decided. None if it is unknown, expired or already decided."""

    async def is_decided(self, request_id: str) -> bool: ...

    async def save_code(self, code_hash: str, code: IssuedCode) -> None: ...

    async def take_code(self, code_hash: str) -> IssuedCode | None:
        """Remove and return the code. None when unknown, expired or already taken."""


# --- memory ---------------------------------------------------------------------------------------------------------


class MemoryOAuthStateStore:
    """Per-process store for one developer process. Entries expire on the injected clock; bounded in size."""

    def __init__(self, *, clock: Callable[[], float] = time.time, max_entries: int = MEMORY_MAX_ENTRIES) -> None:
        self._clock = clock
        self._max = max_entries
        self._entries: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()

    async def save_request(self, request: PendingAuthorization) -> None:
        self._put(_request_key(request.request_id), _dump(request), request.expires_at)

    async def load_request(self, request_id: str) -> PendingAuthorization | None:
        return _load_request(self._get(_request_key(request_id)))

    async def claim_request(self, request_id: str, user_id: str) -> bool:
        with self._lock:
            request = _load_request(self._get_locked(_request_key(request_id)))
            if request is None:
                return False
            owner = self._get_locked(_owner_key(request_id))
            if owner is None:
                self._put_locked(_owner_key(request_id), user_id, request.expires_at)
                return True
            return owner == user_id

    async def consume_request(self, request_id: str) -> PendingAuthorization | None:
        with self._lock:
            request = _load_request(self._get_locked(_request_key(request_id)))
            if request is not None:
                del self._entries[_request_key(request_id)]
                self._put_locked(_decided_key(request_id), "1", request.expires_at)
            return request

    async def is_decided(self, request_id: str) -> bool:
        return self._get(_decided_key(request_id)) is not None

    async def save_code(self, code_hash: str, code: IssuedCode) -> None:
        self._put(_code_key(code_hash), _dump(code), code.expires_at)

    async def take_code(self, code_hash: str) -> IssuedCode | None:
        with self._lock:
            raw = self._get_locked(_code_key(code_hash))
            if raw is not None:
                del self._entries[_code_key(code_hash)]
            return _load_code(raw)

    def __len__(self) -> int:
        return len(self._entries)

    def _put(self, key: str, value: str, expires_at: float) -> None:
        with self._lock:
            self._put_locked(key, value, expires_at)

    def _get(self, key: str) -> str | None:
        with self._lock:
            return self._get_locked(key)

    def _put_locked(self, key: str, value: str, expires_at: float) -> None:
        now = self._clock()
        for stale in [k for k, (exp, _) in self._entries.items() if exp <= now]:
            del self._entries[stale]
        if key not in self._entries and len(self._entries) >= self._max:
            victim = min(self._entries, key=lambda k: self._entries[k][0])
            del self._entries[victim]
            logger.warning("mcp oauth memory store full (%d); dropped the entry closest to expiry", self._max)
        self._entries[key] = (expires_at, value)

    def _get_locked(self, key: str) -> str | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if entry[0] <= self._clock():
            del self._entries[key]
            return None
        return entry[1]


# --- redis ----------------------------------------------------------------------------------------------------------

# KEYS[1] request key, KEYS[2] owner key; ARGV[1] user id. 1 when the caller holds the (live) request. The owner key
# lives exactly as long as the request.
_CLAIM_LUA = """
local ttl = redis.call('PTTL', KEYS[1])
if ttl <= 0 then return 0 end
if redis.call('SET', KEYS[2], ARGV[1], 'NX', 'PX', ttl) then return 1 end
if redis.call('GET', KEYS[2]) == ARGV[1] then return 1 end
return 0
"""
# KEYS[1] request key, KEYS[2] decided key. The request JSON or nil. The decided marker lives as long as the request
# would have, so a second decision is reported as a conflict.
_CONSUME_LUA = """
local value = redis.call('GET', KEYS[1])
if value then
  local ttl = redis.call('PTTL', KEYS[1])
  redis.call('DEL', KEYS[1])
  if ttl > 0 then redis.call('SET', KEYS[2], '1', 'PX', ttl) end
end
return value
"""
# KEYS[1] code key. The code JSON or nil; the key is gone afterwards either way.
_TAKE_LUA = """
local value = redis.call('GET', KEYS[1])
if value then redis.call('DEL', KEYS[1]) end
return value
"""


class RedisOAuthStateStore:
    """Shared by every replica. Keys carry TTLs; the stored `expires_at` is also checked on read."""

    def __init__(self, provider: RedisProvider, *, clock: Callable[[], float] = time.time) -> None:
        self._provider = provider
        self._clock = clock

    async def save_request(self, request: PendingAuthorization) -> None:
        ttl = self._ttl(request.expires_at)
        if ttl:
            await self._call(lambda c: c.set(_request_key(request.request_id), _dump(request), ex=ttl), "write")

    async def load_request(self, request_id: str) -> PendingAuthorization | None:
        raw = await self._call(lambda c: c.get(_request_key(request_id)), "read")
        return self._live_request(_load_request(raw))

    async def claim_request(self, request_id: str, user_id: str) -> bool:
        keys = (_request_key(request_id), _owner_key(request_id))
        return bool(await self._call(lambda c: c.eval(_CLAIM_LUA, 2, *keys, user_id), "write"))

    async def consume_request(self, request_id: str) -> PendingAuthorization | None:
        keys = (_request_key(request_id), _decided_key(request_id))
        raw = await self._call(lambda c: c.eval(_CONSUME_LUA, 2, *keys), "write")
        return self._live_request(_load_request(raw))

    async def is_decided(self, request_id: str) -> bool:
        return bool(await self._call(lambda c: c.exists(_decided_key(request_id)), "read"))

    async def save_code(self, code_hash: str, code: IssuedCode) -> None:
        ttl = self._ttl(code.expires_at)
        if ttl:
            await self._call(lambda c: c.set(_code_key(code_hash), _dump(code), ex=ttl), "write")

    async def take_code(self, code_hash: str) -> IssuedCode | None:
        raw = await self._call(lambda c: c.eval(_TAKE_LUA, 1, _code_key(code_hash)), "write")
        code = _load_code(raw)
        return code if code is not None and code.expires_at > self._clock() else None

    def _ttl(self, expires_at: float) -> int:
        return max(0, math.ceil(expires_at - self._clock()))

    def _live_request(self, request: PendingAuthorization | None) -> PendingAuthorization | None:
        return request if request is not None and request.expires_at > self._clock() else None

    async def _call(self, operation: Callable[[Redis], Awaitable[T]], kind: str) -> T:
        client = await self._provider.client()
        if client is None:
            raise StoreUnavailableError("redis unavailable")
        try:
            return await operation(client)
        except Exception as exc:
            self._provider.mark_down()
            raise StoreUnavailableError(f"redis {kind} failed") from exc


def _request_key(request_id: str) -> str:
    return f"{_PREFIX}request:{request_id}"


def _owner_key(request_id: str) -> str:
    return f"{_PREFIX}request-owner:{request_id}"


def _decided_key(request_id: str) -> str:
    return f"{_PREFIX}request-decided:{request_id}"


def _code_key(code_hash: str) -> str:
    return f"{_PREFIX}code:{code_hash}"


def build_state_store(settings: Settings, provider: RedisProvider | None = None) -> OAuthStateStore:
    """Memory for MCP_STORE=memory, otherwise Redis (the given provider or the shared one)."""
    if settings.MCP_STORE == "memory":
        return MemoryOAuthStateStore()
    return RedisOAuthStateStore(provider or get_redis_provider())
