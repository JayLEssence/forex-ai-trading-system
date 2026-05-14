from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from loguru import logger

from forex_ai_system.execution.broker_interface import (
    BrokerInterface,
    OrderRequest,
    OrderResult,
)


class FailoverState(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    FAILED = "failed"
    RECOVERING = "recovering"


@dataclass
class FailoverConfig:
    max_retries: int = 3
    base_delay_ms: float = 100.0
    max_delay_ms: float = 10000.0
    backoff_factor: float = 2.0
    consecutive_failures_threshold: int = 3
    circuit_breaker_reset_seconds: int = 300
    health_check_interval_seconds: int = 30


@dataclass
class FailoverEvent:
    timestamp: datetime
    from_broker: str
    to_broker: str
    reason: str
    success: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "from_broker": self.from_broker,
            "to_broker": self.to_broker,
            "reason": self.reason,
            "success": self.success,
        }


@dataclass
class BrokerHealthSnapshot:
    name: str
    connected: bool
    latency_ms: float
    consecutive_failures: int
    state: FailoverState
    last_check: datetime = field(default_factory=lambda: datetime.now(UTC))


class BrokerFailoverSystem:
    def __init__(
        self,
        adapters: list[BrokerInterface],
        config: FailoverConfig | None = None,
    ):
        if not adapters:
            raise ValueError("At least one broker adapter required")
        self._adapters = adapters
        self._config = config or FailoverConfig()
        self._current_index: int = 0
        self._events: list[FailoverEvent] = []
        self._consecutive_failures: int = 0
        self._health_snapshots: dict[str, BrokerHealthSnapshot] = {}
        self._circuit_open_until: datetime | None = None
        self._lock = asyncio.Lock()
        self._monitor_task: asyncio.Task | None = None

    @property
    def current_adapter(self) -> BrokerInterface:
        return self._adapters[self._current_index]

    @property
    def config(self) -> FailoverConfig:
        return self._config

    @property
    def events(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self._events[-50:]]

    async def start_monitoring(self) -> None:
        if self._monitor_task is None:
            self._monitor_task = asyncio.create_task(self._monitor_loop())
            logger.info("Failover monitor started")

    async def stop_monitoring(self) -> None:
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
            self._monitor_task = None

    async def execute_order(self, request: OrderRequest) -> OrderResult:
        if self._circuit_open_until:
            if datetime.now(UTC) < self._circuit_open_until:
                logger.warning("Circuit breaker open, blocking order")
                return OrderResult(
                    success=False,
                    message="Circuit breaker is open. All trading blocked.",
                    error="circuit_open",
                )
            self._circuit_open_until = None
            logger.info("Circuit breaker reset")

        async with self._lock:
            for attempt in range(self._config.max_retries):
                adapter = self.current_adapter
                try:
                    result = await adapter.place_order(request)
                    if result.success:
                        self._consecutive_failures = 0
                        self._update_health(adapter.name, True, 0)
                        return result

                    logger.warning(
                        f"Order failed on {adapter.name}: {result.error} "
                        f"(attempt {attempt + 1}/{self._config.max_retries})"
                    )
                except Exception as e:
                    logger.error(
                        f"Exception on {adapter.name}: {e} "
                        f"(attempt {attempt + 1}/{self._config.max_retries})"
                    )

                self._consecutive_failures += 1
                self._update_health(adapter.name, False, 0)

                if attempt < self._config.max_retries - 1:
                    delay = min(
                        self._config.base_delay_ms * (self._config.backoff_factor**attempt),
                        self._config.max_delay_ms,
                    )
                    await asyncio.sleep(delay / 1000.0)

            await self._trigger_failover(
                f"Order failed after {self._config.max_retries} retries"
            )

        if self._current_index == 0 and len(self._adapters) > 1:
            return await self.execute_order(request)

        return OrderResult(
            success=False,
            message="All brokers failed for order",
            error="all_brokers_failed",
        )

    async def close_position_via_failover(self, ticket: int) -> OrderResult:
        for attempt in range(self._config.max_retries):
            adapter = self.current_adapter
            try:
                result = await adapter.close_order(ticket)
                if result.success:
                    return result
            except Exception as e:
                logger.error(f"Close failed on {adapter.name}: {e}")

            if attempt < self._config.max_retries - 1:
                await asyncio.sleep(
                    min(
                        self._config.base_delay_ms * (self._config.backoff_factor**attempt),
                        self._config.max_delay_ms,
                    )
                    / 1000.0
                )

        if self._current_index < len(self._adapters) - 1:
            await self._trigger_failover("Close position failed after retries")
            return await self.close_position_via_failover(ticket)

        return OrderResult(
            success=False,
            message=f"All brokers failed to close position {ticket}",
            error="all_brokers_failed",
        )

    async def check_all_health(self) -> list[BrokerHealthSnapshot]:
        snapshots: list[BrokerHealthSnapshot] = []
        for adapter in self._adapters:
            try:
                health = await adapter.check_connection_health()
                connected = health.get("connected", False)
                latency = health.get("latency_ms", 0.0)
                snap = BrokerHealthSnapshot(
                    name=adapter.name,
                    connected=connected,
                    latency_ms=latency,
                    consecutive_failures=0 if connected else self._consecutive_failures,
                    state=FailoverState.HEALTHY if connected else FailoverState.FAILED,
                )
            except Exception:
                snap = BrokerHealthSnapshot(
                    name=adapter.name,
                    connected=False,
                    latency_ms=0.0,
                    consecutive_failures=self._consecutive_failures + 1,
                    state=FailoverState.FAILED,
                )
            self._health_snapshots[adapter.name] = snap
            snapshots.append(snap)
        return snapshots

    def get_status(self) -> dict[str, Any]:
        return {
            "current_broker": self.current_adapter.name,
            "state": self._get_overall_state().value,
            "consecutive_failures": self._consecutive_failures,
            "healthy_snapshots": self._get_snapshot_summaries(),
            "events_count": len(self._events),
            "circuit_open": self._circuit_open_until is not None,
            "circuit_reset_at": (
                self._circuit_open_until.isoformat()
                if self._circuit_open_until
                else None
            ),
            "available_brokers": [a.name for a in self._adapters],
        }

    async def reset_failover(self) -> None:
        async with self._lock:
            self._current_index = 0
            self._consecutive_failures = 0
            self._circuit_open_until = None
            logger.info("Failover system reset to primary broker")

    async def _trigger_failover(self, reason: str) -> None:
        if self._current_index >= len(self._adapters) - 1:
            logger.critical("All brokers exhausted, opening circuit breaker")
            self._circuit_open_until = datetime.now(UTC).replace(
                second=(
                    datetime.now(UTC).second
                    + self._config.circuit_breaker_reset_seconds
                )
            )
            event = FailoverEvent(
                timestamp=datetime.now(UTC),
                from_broker=self._adapters[self._current_index].name,
                to_broker="none",
                reason=f"{reason} - ALL BROKERS EXHAUSTED",
                success=False,
            )
            self._events.append(event)
            return

        old_name = self._adapters[self._current_index].name
        self._current_index += 1
        new_name = self._adapters[self._current_index].name
        self._consecutive_failures = 0

        event = FailoverEvent(
            timestamp=datetime.now(UTC),
            from_broker=old_name,
            to_broker=new_name,
            reason=reason,
            success=True,
        )
        self._events.append(event)
        logger.warning(f"Failover: {old_name} -> {new_name} ({reason})")

    def _update_health(self, name: str, connected: bool, latency: float) -> None:
        snap = self._health_snapshots.get(name)
        if snap:
            snap.connected = connected
            snap.latency_ms = latency
            snap.consecutive_failures = 0 if connected else snap.consecutive_failures + 1
            snap.state = FailoverState.HEALTHY if connected else FailoverState.DEGRADED
        else:
            self._health_snapshots[name] = BrokerHealthSnapshot(
                name=name,
                connected=connected,
                latency_ms=latency,
                consecutive_failures=0 if connected else 1,
                state=FailoverState.HEALTHY if connected else FailoverState.DEGRADED,
            )

    def _get_snapshot_summaries(self) -> list[dict[str, Any]]:
        return [
            {
                "name": s.name,
                "connected": s.connected,
                "latency_ms": s.latency_ms,
                "consecutive_failures": s.consecutive_failures,
                "state": s.state.value,
            }
            for s in self._health_snapshots.values()
        ]

    def _get_overall_state(self) -> FailoverState:
        if self._circuit_open_until:
            return FailoverState.FAILED
        if self._consecutive_failures >= self._config.consecutive_failures_threshold:
            return FailoverState.DEGRADED
        return FailoverState.HEALTHY

    async def _monitor_loop(self) -> None:
        while True:
            try:
                await self.check_all_health()
                if self._consecutive_failures >= self._config.consecutive_failures_threshold:
                    if self._current_index < len(self._adapters) - 1:
                        await self._trigger_failover("Health monitor triggered failover")
            except Exception as e:
                logger.warning(f"Failover monitor error: {e}")
            await asyncio.sleep(self._config.health_check_interval_seconds)
