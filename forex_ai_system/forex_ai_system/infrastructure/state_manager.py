from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class StateSnapshot:
    snapshot_id: str
    node_id: str
    service_name: str
    state_type: str
    data: dict[str, Any]
    version: int
    timestamp: float
    checksum: str = ""

    def __post_init__(self):
        if not self.checksum:
            import hashlib

            raw = json.dumps(self.data, sort_keys=True, default=str)
            self.checksum = hashlib.sha256(raw.encode()).hexdigest()[:16]


@dataclass
class StateRecoveryPoint:
    point_id: str
    node_id: str
    snapshots: list[StateSnapshot]
    global_version: int
    timestamp: float
    status: str = "pending"

    def to_json(self) -> str:
        return json.dumps(asdict(self), default=str)

    @classmethod
    def from_json(cls, data: str) -> StateRecoveryPoint:
        return cls(**json.loads(data))


class DistributedStateManager:
    def __init__(
        self,
        node_id: str,
        redis_url: str = "redis://localhost:6379/0",
        postgres_dsn: str = "",
        snapshot_interval: float = 60.0,
    ):
        self._node_id = node_id
        self._redis_url = redis_url
        self._postgres_dsn = postgres_dsn
        self._snapshot_interval = snapshot_interval
        self._redis = None
        self._pg_pool = None
        self._running = False
        self._snapshot_task: asyncio.Task | None = None
        self._global_version: int = 0
        self._state_cache: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        try:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
            await self._redis.ping()
            logger.info("StateManager redis connected: %s", self._redis_url)
        except ImportError:
            logger.warning("redis not installed; using in-memory state only")
        except Exception:
            logger.warning("Redis unavailable; using in-memory state only")

        if self._postgres_dsn:
            try:
                from sqlalchemy.ext.asyncio import create_async_engine

                self._pg_pool = create_async_engine(self._postgres_dsn)
                logger.info("StateManager postgres connected")
            except Exception:
                logger.warning("PostgreSQL unavailable; using Redis + memory only")

        self._running = True
        self._snapshot_task = asyncio.create_task(self._periodic_snapshot())
        logger.info("DistributedStateManager started for node %s", self._node_id)

    async def stop(self) -> None:
        self._running = False
        if self._snapshot_task:
            self._snapshot_task.cancel()
            try:
                await self._snapshot_task
            except asyncio.CancelledError:
                pass
        if self._pg_pool:
            await self._pg_pool.dispose()
        logger.info("DistributedStateManager stopped for node %s", self._node_id)

    async def set_state(self, service: str, key: str, value: Any) -> None:
        async with self._lock:
            full_key = f"{service}:{key}"
            self._state_cache[full_key] = {
                "value": value,
                "version": self._global_version,
                "updated_at": time.time(),
                "node_id": self._node_id,
            }
            self._global_version += 1

            if self._redis:
                try:
                    await self._redis.hset(
                        f"state:{self._node_id}:{service}",
                        key,
                        json.dumps({"value": value, "version": self._global_version}, default=str),
                    )
                    await self._redis.expire(f"state:{self._node_id}:{service}", 86400)
                except Exception:
                    logger.warning("Failed to write state to Redis: %s/%s", service, key)

    async def get_state(self, service: str, key: str) -> Any | None:
        full_key = f"{service}:{key}"
        if full_key in self._state_cache:
            return self._state_cache[full_key]["value"]

        if self._redis:
            try:
                raw = await self._redis.hget(f"state:{self._node_id}:{service}", key)
                if raw:
                    data = json.loads(raw)
                    self._state_cache[full_key] = {
                        "value": data["value"],
                        "version": data.get("version", 0),
                        "updated_at": time.time(),
                        "node_id": self._node_id,
                    }
                    return data["value"]
            except Exception:
                logger.warning("Failed to read state from Redis: %s/%s", service, key)

        return None

    async def get_all_service_state(self, service: str) -> dict[str, Any]:
        result = {}

        cache_keys = [k for k in self._state_cache if k.startswith(f"{service}:")]
        for key in cache_keys:
            state_key = key.split(":", 1)[1]
            result[state_key] = self._state_cache[key]["value"]

        if self._redis and not result:
            try:
                raw = await self._redis.hgetall(f"state:{self._node_id}:{service}")
                for key, val in raw.items():
                    data = json.loads(val)
                    result[key] = data["value"]
            except Exception:
                logger.warning("Failed to read all state from Redis: %s", service)

        return result

    async def _periodic_snapshot(self) -> None:
        while self._running:
            try:
                await self.take_snapshot("periodic")
                await asyncio.sleep(self._snapshot_interval)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Periodic snapshot failed")

    async def delete_state(self, service: str, key: str) -> None:
        async with self._lock:
            full_key = f"{service}:{key}"
            self._state_cache.pop(full_key, None)
            if self._redis:
                try:
                    await self._redis.hdel(f"state:{self._node_id}:{service}", key)
                except Exception:
                    pass

    async def take_snapshot(self, snapshot_type: str = "periodic") -> StateSnapshot:
        cache_copy = {}
        async with self._lock:
            cache_copy = dict(self._state_cache)

        snapshot = StateSnapshot(
            snapshot_id=str(uuid.uuid4()),
            node_id=self._node_id,
            service_name="all",
            state_type=snapshot_type,
            data={"state": cache_copy, "global_version": self._global_version},
            version=self._global_version,
            timestamp=time.time(),
        )

        key = f"snapshot:{self._node_id}:{snapshot.snapshot_id}"
        if self._redis:
            try:
                await self._redis.setex(key, 604800, snapshot.to_json())
                await self._redis.lpush(f"snapshots:{self._node_id}", snapshot.snapshot_id)
                await self._redis.ltrim(f"snapshots:{self._node_id}", 0, 99)
            except Exception:
                logger.warning("Failed to store snapshot in Redis")

        logger.info(
            "Snapshot %s taken (node=%s, type=%s, version=%d)",
            snapshot.snapshot_id,
            self._node_id,
            snapshot_type,
            self._global_version,
        )
        return snapshot

    async def get_latest_snapshot(self) -> StateSnapshot | None:
        if self._redis:
            try:
                snapshot_ids = await self._redis.lrange(f"snapshots:{self._node_id}", 0, 0)
                if snapshot_ids:
                    raw = await self._redis.get(f"snapshot:{self._node_id}:{snapshot_ids[0]}")
                    if raw:
                        return StateSnapshot.from_json(raw)
            except Exception:
                logger.warning("Failed to read latest snapshot from Redis")
        return None

    async def restore_from_snapshot(self, snapshot: StateSnapshot) -> int:
        restored = 0
        state_data = snapshot.data.get("state", {})
        async with self._lock:
            for full_key, entry in state_data.items():
                self._state_cache[full_key] = dict(entry)
                restored += 1
            self._global_version = snapshot.data.get("global_version", self._global_version)

            if self._redis:
                try:
                    for full_key, entry in state_data.items():
                        service, _, key = full_key.partition(":")
                        if service and key:
                            await self._redis.hset(
                                f"state:{self._node_id}:{service}",
                                key,
                                json.dumps(
                                    {"value": entry["value"], "version": entry.get("version", 0)},
                                    default=str,
                                ),
                            )
                except Exception:
                    logger.warning("Failed to restore state to Redis")

        logger.info(
            "Restored %d state entries from snapshot %s (version=%d)",
            restored,
            snapshot.snapshot_id,
            self._global_version,
        )
        return restored

    async def create_recovery_point(self) -> StateRecoveryPoint:
        snapshot = await self.take_snapshot("recovery")
        point = StateRecoveryPoint(
            point_id=str(uuid.uuid4()),
            node_id=self._node_id,
            snapshots=[snapshot],
            global_version=self._global_version,
            timestamp=time.time(),
            status="created",
        )

        if self._redis:
            try:
                await self._redis.setex(
                    f"recovery:{self._node_id}:{point.point_id}",
                    86400 * 7,
                    point.to_json(),
                )
                await self._redis.set(f"recovery:latest:{self._node_id}", point.point_id)
            except Exception:
                logger.warning("Failed to store recovery point")

        logger.info("Recovery point %s created for node %s", point.point_id, self._node_id)
        return point

    async def restore_latest_recovery_point(self) -> StateRecoveryPoint | None:
        if not self._redis:
            logger.warning("No Redis available for recovery")
            return None

        try:
            latest_id = await self._redis.get(f"recovery:latest:{self._node_id}")
            if not latest_id:
                logger.warning("No recovery point found for node %s", self._node_id)
                return None

            raw = await self._redis.get(f"recovery:{self._node_id}:{latest_id}")
            if not raw:
                logger.warning("Recovery point %s not found", latest_id)
                return None

            point = StateRecoveryPoint.from_json(raw)
            restored_count = 0
            for snapshot in point.snapshots:
                restored_count += await self.restore_from_snapshot(snapshot)

            point.status = "restored"
            logger.info(
                "Restored recovery point %s: %d entries from %d snapshots",
                point.point_id,
                restored_count,
                len(point.snapshots),
            )
            return point
        except Exception:
            logger.exception("Failed to restore recovery point")
            return None

    async def replay_events(
        self,
        event_log: list[dict[str, Any]],
        from_version: int = 0,
    ) -> int:
        replayed = 0
        for entry in event_log:
            if entry.get("version", 0) <= from_version:
                continue
            service = entry.get("service", "")
            key = entry.get("key", "")
            value = entry.get("value")
            if service and key:
                await self.set_state(service, key, value)
                replayed += 1
        logger.info("Replayed %d events from version %d", replayed, from_version)
        return replayed

    async def health(self) -> dict[str, Any]:
        redis_ok = False
        if self._redis:
            try:
                await self._redis.ping()
                redis_ok = True
            except Exception:
                pass
        return {
            "node_id": self._node_id,
            "running": self._running,
            "redis_connected": redis_ok,
            "cache_entries": len(self._state_cache),
            "global_version": self._global_version,
        }

    async def replicate_to_node(self, target_node_id: str) -> int:
        snapshot = await self.take_snapshot("replication")
        if self._redis:
            try:
                await self._redis.setex(
                    f"replication:{target_node_id}:{self._node_id}:{snapshot.snapshot_id}",
                    3600,
                    snapshot.to_json(),
                )
                logger.info(
                    "Replicated snapshot %s to node %s",
                    snapshot.snapshot_id,
                    target_node_id,
                )
            except Exception:
                logger.warning("Failed to replicate to node %s", target_node_id)
        return snapshot.version

    def to_json(self) -> str:
        return json.dumps(
            {
                "node_id": self._node_id,
                "running": self._running,
                "global_version": self._global_version,
                "cache_entries": len(self._state_cache),
            }
        )
