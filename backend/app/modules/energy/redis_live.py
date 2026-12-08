"""Redis live snapshot + pub/sub fan-out for WebSocket replicas."""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from redis.asyncio import Redis, from_url

from app.core.config import settings
from app.modules.energy.schemas import TelemetryRecord

logger = logging.getLogger("volta.redis")

# Store + publish only when the tick is not older than the stored latest, atomically.
# KEYS: live key, timestamp key, channel. ARGV: body, epoch ms, ttl seconds.
# Returns 1 when stored and published, 0 when the tick was older and dropped.
_SET_IF_NEWER_LUA = """
local current = redis.call('GET', KEYS[2])
if current and tonumber(current) > tonumber(ARGV[2]) then
    return 0
end
redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[3])
redis.call('SET', KEYS[2], ARGV[2], 'EX', ARGV[3])
redis.call('PUBLISH', KEYS[3], ARGV[1])
return 1
"""


class RedisLiveStore:
    def __init__(self, client: Redis | None = None) -> None:
        self._client = client
        self._owns_client = client is None

    def live_key(self, household_id: str) -> str:
        return f"{settings.REDIS_KEY_PREFIX}{household_id}"

    def channel(self, household_id: str) -> str:
        return f"{settings.REDIS_KEY_PREFIX}ch:{household_id}"

    def timestamp_key(self, household_id: str) -> str:
        return f"{settings.REDIS_KEY_PREFIX}ts:{household_id}"

    async def connect(self) -> None:
        if self._client is None:
            self._client = from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
            )

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    async def ping(self) -> bool:
        assert self._client is not None
        return bool(await self._client.ping())

    async def set_and_publish(self, record: TelemetryRecord) -> bool:
        """
        Make `record` the live snapshot and push it to subscribers, unless a
        newer tick is already stored (a backfill or an out-of-order retry must
        not be shown as "right now"). Returns whether it was published.
        """
        assert self._client is not None
        hid = record.household_id
        published = await self._client.eval(
            _SET_IF_NEWER_LUA,
            3,
            self.live_key(hid),
            self.timestamp_key(hid),
            self.channel(hid),
            record.model_dump_json(),
            str(int(record.timestamp.timestamp() * 1000)),
            str(max(30, settings.REDIS_LIVE_TTL_SECONDS)),
        )
        if not int(published or 0):
            logger.debug("older tick not published live household=%s at=%s", hid, record.timestamp)
            return False
        return True

    async def get_latest(self, household_id: str) -> TelemetryRecord | None:
        assert self._client is not None
        raw = await self._client.get(self.live_key(household_id))
        if not raw:
            return None
        return TelemetryRecord.model_validate_json(raw)

    async def subscribe(self, household_id: str) -> AsyncIterator[str]:
        assert self._client is not None
        pubsub = self._client.pubsub()
        await pubsub.subscribe(self.channel(household_id))
        try:
            async for message in pubsub.listen():
                if message is None:
                    continue
                if message.get("type") != "message":
                    continue
                data = message.get("data")
                if isinstance(data, str) and data:
                    yield data
        finally:
            await pubsub.unsubscribe(self.channel(household_id))
            await pubsub.aclose()
