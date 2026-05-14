from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class LatencySample:
    operation: str
    latency_ms: float
    symbol: str = ""
    success: bool = True
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "latency_ms": self.latency_ms,
            "symbol": self.symbol,
            "success": self.success,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class LatencyStats:
    min_ms: float = 0.0
    max_ms: float = 0.0
    avg_ms: float = 0.0
    p50_ms: float = 0.0
    p95_ms: float = 0.0
    p99_ms: float = 0.0
    sample_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_ms": round(self.min_ms, 1),
            "max_ms": round(self.max_ms, 1),
            "avg_ms": round(self.avg_ms, 1),
            "p50_ms": round(self.p50_ms, 1),
            "p95_ms": round(self.p95_ms, 1),
            "p99_ms": round(self.p99_ms, 1),
            "sample_count": self.sample_count,
        }


class LatencyMonitor:
    def __init__(self, max_samples: int = 10000):
        self._samples: deque[LatencySample] = deque(maxlen=max_samples)
        self._max_samples = max_samples
        self._order_count: int = 0
        self._failure_count: int = 0

    @property
    def order_count(self) -> int:
        return self._order_count

    @property
    def failure_count(self) -> int:
        return self._failure_count

    def record(
        self,
        operation: str,
        latency_ms: float,
        symbol: str = "",
        success: bool = True,
    ) -> LatencySample:
        sample = LatencySample(
            operation=operation,
            latency_ms=latency_ms,
            symbol=symbol,
            success=success,
        )
        self._samples.append(sample)
        self._order_count += 1
        if not success:
            self._failure_count += 1
        return sample

    def record_execution(
        self,
        operation: str,
        symbol: str = "",
    ) -> LatencyContext:
        return LatencyContext(self, operation, symbol)


class LatencyContext:
    def __init__(self, monitor: LatencyMonitor, operation: str, symbol: str = ""):
        self._monitor = monitor
        self._operation = operation
        self._symbol = symbol
        self._start: float = 0.0
        self._success = True

    def __enter__(self) -> LatencyContext:
        self._start = time.monotonic()
        return self

    def __exit__(self, *args: Any) -> None:
        elapsed = (time.monotonic() - self._start) * 1000
        self._monitor.record(
            operation=self._operation,
            latency_ms=elapsed,
            symbol=self._symbol,
            success=self._success,
        )

    def set_success(self, success: bool) -> None:
        self._success = success


async def async_latency_context(
    monitor: LatencyMonitor,
    operation: str,
    symbol: str = "",
) -> LatencyContext:
    return LatencyContext(monitor, operation, symbol)


class LatencyThresholds:
    PLACE_ORDER_WARN_MS: float = 500.0
    CLOSE_ORDER_WARN_MS: float = 500.0
    MODIFY_ORDER_WARN_MS: float = 500.0
    GET_POSITIONS_WARN_MS: float = 1000.0
    BALANCE_WARN_MS: float = 1000.0
    HEALTH_CHECK_WARN_MS: float = 2000.0
    PLACE_ORDER_CRITICAL_MS: float = 2000.0
    CLOSE_ORDER_CRITICAL_MS: float = 2000.0
    BROKER_DEGRADE_MS: float = 5000.0

    def check_warning(self, operation: str, latency_ms: float) -> bool:
        threshold = getattr(self, f"{operation.upper()}_WARN_MS", None)
        if threshold is None:
            threshold = getattr(self, f"{operation.upper()}_CRITICAL_MS", None)
        if threshold is None:
            return False
        return latency_ms > threshold

    def check_critical(self, operation: str, latency_ms: float) -> bool:
        threshold = getattr(self, f"{operation.upper()}_CRITICAL_MS", None)
        if threshold is None:
            return False
        return latency_ms > threshold

    def is_broker_degraded(self, latency_ms: float) -> bool:
        return latency_ms > self.BROKER_DEGRADE_MS
