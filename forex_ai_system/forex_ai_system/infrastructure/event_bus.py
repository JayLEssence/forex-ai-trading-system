from __future__ import annotations

import asyncio
import json
import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class EventType(StrEnum):
    SIGNAL_GENERATED = "signal_generated"
    STRATEGY_SELECTED = "strategy_selected"
    TRADE_EXECUTED = "trade_executed"
    RISK_TRIGGERED = "risk_triggered"
    SYSTEM_HEALTH_UPDATE = "system_health_update"
    BROKER_FAILURE = "broker_failure"
    NODE_FAILURE = "node_failure"
    NODE_HEALTH_CHANGE = "node_health_change"
    NODE_FAILOVER = "node_failover"
    CAPITAL_SCALE_CHANGE = "capital_scale_change"
    MARKET_DATA_UPDATE = "market_data_update"
    ORDER_STATUS_CHANGE = "order_status_change"
    POSITION_UPDATE = "position_update"
    BACKTEST_COMPLETE = "backtest_complete"
    EMERGENCY_STOP = "emergency_stop"
    SYSTEM_STARTUP = "system_startup"
    SYSTEM_SHUTDOWN = "system_shutdown"
    CONFIG_CHANGE = "config_change"
    DEPLOYMENT_STARTED = "deployment_started"
    DEPLOYMENT_COMPLETE = "deployment_complete"
    RECOVERY_STARTED = "recovery_started"
    RECOVERY_COMPLETE = "recovery_complete"
    AUDIT_EVENT = "audit_event"


@dataclass
class EventMessage:
    event_type: EventType
    source_node: str
    source_service: str
    payload: dict[str, Any]
    event_id: str = ""
    timestamp: float = 0.0
    correlation_id: str = ""
    headers: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = time.time()
        if not self.event_id:
            import uuid

            self.event_id = str(uuid.uuid4())

    def to_json(self) -> str:
        return json.dumps(asdict(self), default=str)

    @classmethod
    def from_json(cls, data: str) -> EventMessage:
        raw = json.loads(data)
        raw["event_type"] = EventType(raw["event_type"])
        return cls(**raw)


EventHandler = Callable[[EventMessage], Awaitable[None]]


class EventBus(ABC):
    @abstractmethod
    async def publish(self, event: EventMessage) -> None: ...

    @abstractmethod
    async def subscribe(self, event_type: EventType, handler: EventHandler) -> None: ...

    @abstractmethod
    async def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None: ...

    @abstractmethod
    async def start(self) -> None: ...

    @abstractmethod
    async def stop(self) -> None: ...

    @abstractmethod
    async def health(self) -> bool: ...


class InMemoryEventBus(EventBus):
    def __init__(self):
        self._handlers: dict[EventType, list[EventHandler]] = {}
        self._running = False

    async def publish(self, event: EventMessage) -> None:
        if not self._running:
            logger.warning("EventBus not running, dropping event %s", event.event_id)
            return
        handlers = self._handlers.get(event.event_type, [])
        logger.debug("Publishing %s to %d handlers", event.event_type.value, len(handlers))
        for handler in handlers:
            try:
                await handler(event)
            except Exception:
                logger.exception("Handler failed for %s", event.event_type.value)

    async def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)
        logger.info(
            "Subscribed handler for %s (total: %d)",
            event_type.value,
            len(self._handlers[event_type]),
        )

    async def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
        if event_type in self._handlers:
            self._handlers[event_type] = [h for h in self._handlers[event_type] if h is not handler]

    async def start(self) -> None:
        self._running = True
        logger.info("InMemoryEventBus started")

    async def stop(self) -> None:
        self._running = False
        self._handlers.clear()
        logger.info("InMemoryEventBus stopped")

    async def health(self) -> bool:
        return self._running


try:
    import aiokafka

    class KafkaEventBus(EventBus):
        def __init__(
            self,
            bootstrap_servers: str = "localhost:9092",
            client_id: str = "forex-ai",
            group_id: str = "forex-ai-group",
        ):
            self._bootstrap_servers = bootstrap_servers
            self._client_id = client_id
            self._group_id = group_id
            self._producer: aiokafka.AIOKafkaProducer | None = None
            self._consumer: aiokafka.AIOKafkaConsumer | None = None
            self._handlers: dict[EventType, list[EventHandler]] = {}
            self._running = False
            self._consumer_task: asyncio.Task | None = None

            self._topic_map: dict[EventType, str] = {
                EventType.SIGNAL_GENERATED: "forex-signals",
                EventType.STRATEGY_SELECTED: "forex-strategies",
                EventType.TRADE_EXECUTED: "forex-trades",
                EventType.RISK_TRIGGERED: "forex-risk",
                EventType.SYSTEM_HEALTH_UPDATE: "forex-health",
                EventType.BROKER_FAILURE: "forex-broker",
                EventType.NODE_FAILURE: "forex-nodes",
                EventType.NODE_HEALTH_CHANGE: "forex-nodes",
                EventType.NODE_FAILOVER: "forex-nodes",
                EventType.CAPITAL_SCALE_CHANGE: "forex-capital",
                EventType.MARKET_DATA_UPDATE: "forex-marketdata",
                EventType.ORDER_STATUS_CHANGE: "forex-orders",
                EventType.POSITION_UPDATE: "forex-positions",
                EventType.BACKTEST_COMPLETE: "forex-backtest",
                EventType.EMERGENCY_STOP: "forex-emergency",
                EventType.SYSTEM_STARTUP: "forex-system",
                EventType.SYSTEM_SHUTDOWN: "forex-system",
                EventType.CONFIG_CHANGE: "forex-config",
                EventType.DEPLOYMENT_STARTED: "forex-deploy",
                EventType.DEPLOYMENT_COMPLETE: "forex-deploy",
                EventType.RECOVERY_STARTED: "forex-recovery",
                EventType.RECOVERY_COMPLETE: "forex-recovery",
                EventType.AUDIT_EVENT: "forex-audit",
            }
            self._topics: set[str] = set(self._topic_map.values())

        async def publish(self, event: EventMessage) -> None:
            if not self._producer or not self._running:
                logger.warning("Kafka producer not ready, dropping event %s", event.event_id)
                return
            topic = self._topic_map.get(event.event_type, "forex-default")
            try:
                await self._producer.send_and_wait(
                    topic,
                    value=event.to_json().encode("utf-8"),
                    key=event.event_type.value.encode("utf-8"),
                )
            except Exception:
                logger.exception("Failed to publish %s to %s", event.event_id, topic)

        async def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
            if event_type not in self._handlers:
                self._handlers[event_type] = []
            self._handlers[event_type].append(handler)
            logger.info("Subscribed handler for %s", event_type.value)

        async def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
            if event_type in self._handlers:
                self._handlers[event_type] = [
                    h for h in self._handlers[event_type] if h is not handler
                ]

        async def start(self) -> None:
            self._producer = aiokafka.AIOKafkaProducer(
                bootstrap_servers=self._bootstrap_servers,
                client_id=f"{self._client_id}-producer",
            )
            await self._producer.start()

            self._consumer = aiokafka.AIOKafkaConsumer(
                *self._topics,
                bootstrap_servers=self._bootstrap_servers,
                group_id=self._group_id,
                client_id=f"{self._client_id}-consumer",
                value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            )
            await self._consumer.start()
            self._running = True
            self._consumer_task = asyncio.create_task(self._consume_loop())
            logger.info("KafkaEventBus started on %s", self._bootstrap_servers)

        async def stop(self) -> None:
            self._running = False
            if self._consumer_task:
                self._consumer_task.cancel()
                try:
                    await self._consumer_task
                except asyncio.CancelledError:
                    pass
            if self._consumer:
                await self._consumer.stop()
            if self._producer:
                await self._producer.stop()
            logger.info("KafkaEventBus stopped")

        async def health(self) -> bool:
            return self._running and self._producer is not None and self._consumer is not None

        async def _consume_loop(self) -> None:
            if not self._consumer:
                return
            try:
                async for msg in self._consumer:
                    if not self._running:
                        break
                    try:
                        raw_value = msg.value
                        if isinstance(raw_value, bytes):
                            raw_value = json.loads(raw_value.decode("utf-8"))
                        raw_value["event_type"] = EventType(raw_value["event_type"])
                        event = EventMessage(**raw_value)
                        handlers = self._handlers.get(event.event_type, [])
                        for handler in handlers:
                            try:
                                await handler(event)
                            except Exception:
                                logger.exception("Handler failed for %s", event.event_type.value)
                    except Exception:
                        logger.exception("Failed to process Kafka message")
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Kafka consumer loop crashed")

except ImportError:

    class KafkaEventBus(EventBus):
        def __init__(self, **kwargs):
            raise RuntimeError("aiokafka not installed. Install with: pip install aiokafka")

        async def publish(self, event: EventMessage) -> None:
            raise RuntimeError("KafkaEventBus unavailable: aiokafka not installed")

        async def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
            raise RuntimeError("KafkaEventBus unavailable: aiokafka not installed")

        async def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
            raise RuntimeError("KafkaEventBus unavailable: aiokafka not installed")

        async def start(self) -> None:
            raise RuntimeError("KafkaEventBus unavailable: aiokafka not installed")

        async def stop(self) -> None:
            raise RuntimeError("KafkaEventBus unavailable: aiokafka not installed")

        async def health(self) -> bool:
            return False


try:
    import redis.asyncio as aioredis

    class RedisEventBus(EventBus):
        def __init__(
            self,
            redis_url: str = "redis://localhost:6379/0",
            channel_prefix: str = "forex:events:",
        ):
            self._redis_url = redis_url
            self._channel_prefix = channel_prefix
            self._redis: aioredis.Redis | None = None
            self._pubsub: aioredis.client.PubSub | None = None
            self._handlers: dict[EventType, list[EventHandler]] = {}
            self._running = False
            self._listener_task: asyncio.Task | None = None

        def _channel_name(self, event_type: EventType) -> str:
            return f"{self._channel_prefix}{event_type.value}"

        async def publish(self, event: EventMessage) -> None:
            if not self._redis or not self._running:
                logger.warning("Redis not ready, dropping event %s", event.event_id)
                return
            channel = self._channel_name(event.event_type)
            try:
                await self._redis.publish(channel, event.to_json())
            except Exception:
                logger.exception("Failed to publish %s to %s", event.event_id, channel)

        async def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
            if event_type not in self._handlers:
                self._handlers[event_type] = []
            self._handlers[event_type].append(handler)
            logger.info("Subscribed handler for %s", event_type.value)

        async def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
            if event_type in self._handlers:
                self._handlers[event_type] = [
                    h for h in self._handlers[event_type] if h is not handler
                ]

        async def start(self) -> None:
            self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
            self._pubsub = self._redis.pubsub()
            all_channels = [self._channel_name(et) for et in EventType]
            await self._pubsub.subscribe(*all_channels)
            self._running = True
            self._listener_task = asyncio.create_task(self._listen_loop())
            logger.info("RedisEventBus started on %s", self._redis_url)

        async def stop(self) -> None:
            self._running = False
            if self._listener_task:
                self._listener_task.cancel()
                try:
                    await self._listener_task
                except asyncio.CancelledError:
                    pass
            if self._pubsub:
                await self._pubsub.unsubscribe()
            if self._redis:
                await self._redis.close()
            logger.info("RedisEventBus stopped")

        async def health(self) -> bool:
            if not self._redis or not self._running:
                return False
            try:
                await self._redis.ping()
                return True
            except Exception:
                return False

        async def _listen_loop(self) -> None:
            if not self._pubsub:
                return
            try:
                async for message in self._pubsub.listen():
                    if not self._running:
                        break
                    if message["type"] != "message":
                        continue
                    try:
                        raw = json.loads(message["data"])
                        raw["event_type"] = EventType(raw["event_type"])
                        event = EventMessage(**raw)
                        handlers = self._handlers.get(event.event_type, [])
                        for handler in handlers:
                            try:
                                await handler(event)
                            except Exception:
                                logger.exception("Handler failed for %s", event.event_type.value)
                    except Exception:
                        logger.exception("Failed to process Redis message")
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Redis listener loop crashed")

except ImportError:

    class RedisEventBus(EventBus):
        def __init__(self, **kwargs):
            raise RuntimeError("redis-py not installed. Install with: pip install redis")

        async def publish(self, event: EventMessage) -> None:
            raise RuntimeError("RedisEventBus unavailable: redis not installed")

        async def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
            raise RuntimeError("RedisEventBus unavailable: redis not installed")

        async def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
            raise RuntimeError("RedisEventBus unavailable: redis not installed")

        async def start(self) -> None:
            raise RuntimeError("RedisEventBus unavailable: redis not installed")

        async def stop(self) -> None:
            raise RuntimeError("RedisEventBus unavailable: redis not installed")

        async def health(self) -> bool:
            return False


_event_bus_instance: EventBus | None = None


def get_event_bus() -> EventBus:
    global _event_bus_instance
    if _event_bus_instance is None:
        _event_bus_instance = InMemoryEventBus()
    return _event_bus_instance


def set_event_bus(bus: EventBus) -> None:
    global _event_bus_instance
    _event_bus_instance = bus
