from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class LatencySample:
    timestamp: datetime
    operation: str
    latency_ms: float
    success: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "operation": self.operation,
            "latency_ms": round(self.latency_ms, 2),
            "success": self.success,
        }


@dataclass
class SlippageSample:
    timestamp: datetime
    symbol: str
    expected_price: float
    executed_price: float
    slippage_bps: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "symbol": self.symbol,
            "expected_price": self.expected_price,
            "executed_price": self.executed_price,
            "slippage_bps": round(self.slippage_bps, 2),
        }


@dataclass
class MissedOpportunity:
    timestamp: datetime
    symbol: str
    reason: str
    estimated_pnl: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "symbol": self.symbol,
            "reason": self.reason,
            "estimated_pnl": round(self.estimated_pnl, 2),
        }


@dataclass
class RollingLatency:
    values: deque[float] = field(default_factory=lambda: deque(maxlen=1000))

    def add(self, ms: float) -> None:
        self.values.append(ms)

    @property
    def avg(self) -> float:
        if not self.values:
            return 0.0
        return sum(self.values) / len(self.values)

    @property
    def p50(self) -> float:
        return self._percentile(50)

    @property
    def p95(self) -> float:
        return self._percentile(95)

    @property
    def p99(self) -> float:
        return self._percentile(99)

    def _percentile(self, pct: int) -> float:
        if not self.values:
            return 0.0
        sorted_vals = sorted(self.values)
        idx = max(0, min(len(sorted_vals) - 1, int(len(sorted_vals) * pct / 100)))
        return sorted_vals[idx]


class ExecutionQualityMonitor:
    def __init__(self, window_size: int = 1000):
        self._latency_by_op: dict[str, RollingLatency] = {}
        self._all_latency = RollingLatency()
        self._slippage_samples: deque[SlippageSample] = deque(maxlen=500)
        self._missed_opportunities: deque[MissedOpportunity] = deque(maxlen=200)
        self._stale_events: int = 0
        self._delayed_signals: int = 0
        self._total_operations: int = 0
        self._successful_operations: int = 0
        self._window_size = window_size
        self._signal_gen_times: deque[float] = deque(maxlen=500)

    def record_latency(self, operation: str, latency_ms: float, success: bool = True) -> None:
        if operation not in self._latency_by_op:
            self._latency_by_op[operation] = RollingLatency()
        self._latency_by_op[operation].add(latency_ms)
        self._all_latency.add(latency_ms)
        self._total_operations += 1
        if success:
            self._successful_operations += 1

    def record_signal_generation(self, duration_ms: float) -> None:
        self._signal_gen_times.append(duration_ms)
        self.record_latency("signal_generation", duration_ms)

    def record_api_response(self, duration_ms: float, success: bool = True) -> None:
        self.record_latency("api_response", duration_ms, success)

    def record_broker_execution(self, duration_ms: float, success: bool = True) -> None:
        self.record_latency("broker_execution", duration_ms, success)

    def record_slippage(
        self, symbol: str, expected: float, executed: float,
    ) -> None:
        bps = abs(executed - expected) / expected * 10000
        self._slippage_samples.append(SlippageSample(
            timestamp=datetime.now(UTC),
            symbol=symbol,
            expected_price=expected,
            executed_price=executed,
            slippage_bps=bps,
        ))

    def record_delayed_signal(self) -> None:
        self._delayed_signals += 1

    def record_stale_data(self) -> None:
        self._stale_events += 1

    def record_missed_opportunity(
        self, symbol: str, reason: str, estimated_pnl: float = 0.0,
    ) -> None:
        self._missed_opportunities.append(MissedOpportunity(
            timestamp=datetime.now(UTC),
            symbol=symbol,
            reason=reason,
            estimated_pnl=estimated_pnl,
        ))

    @property
    def execution_reliability(self) -> float:
        if self._total_operations == 0:
            return 100.0
        return self._successful_operations / self._total_operations * 100

    @property
    def avg_slippage_bps(self) -> float:
        if not self._slippage_samples:
            return 0.0
        return sum(s.slippage_bps for s in self._slippage_samples) / len(self._slippage_samples)

    @property
    def total_slippage_events(self) -> int:
        return len(self._slippage_samples)

    def get_metrics(self) -> dict[str, Any]:
        signal_lat = self._latency_by_op.get("signal_generation")
        api_lat = self._latency_by_op.get("api_response")
        broker_lat = self._latency_by_op.get("broker_execution")

        _empty_sig = {"avg_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "samples": 0}
        _empty_api = {"avg_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "samples": 0}
        _empty_brk = {"avg_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "samples": 0}

        return {
            "signal_generation": {
                "avg_ms": round(signal_lat.avg, 2) if signal_lat else 0.0,
                "p50_ms": round(signal_lat.p50, 2) if signal_lat else 0.0,
                "p95_ms": round(signal_lat.p95, 2) if signal_lat else 0.0,
                "p99_ms": round(signal_lat.p99, 2) if signal_lat else 0.0,
                "samples": len(signal_lat.values) if signal_lat else 0,
            } if signal_lat else _empty_sig,
            "api_response": {
                "avg_ms": round(api_lat.avg, 2) if api_lat else 0.0,
                "p95_ms": round(api_lat.p95, 2) if api_lat else 0.0,
                "p99_ms": round(api_lat.p99, 2) if api_lat else 0.0,
                "samples": len(api_lat.values) if api_lat else 0,
            } if api_lat else _empty_api,
            "broker_execution": {
                "avg_ms": round(broker_lat.avg, 2) if broker_lat else 0.0,
                "p95_ms": round(broker_lat.p95, 2) if broker_lat else 0.0,
                "p99_ms": round(broker_lat.p99, 2) if broker_lat else 0.0,
                "samples": len(broker_lat.values) if broker_lat else 0,
            } if broker_lat else _empty_brk,
            "overall": {
                "avg_ms": round(self._all_latency.avg, 2),
                "p95_ms": round(self._all_latency.p95, 2),
                "p99_ms": round(self._all_latency.p99, 2),
                "total_samples": self._total_operations,
            },
            "slippage": {
                "avg_bps": round(self.avg_slippage_bps, 2),
                "total_events": self.total_slippage_events,
                "recent": [s.to_dict() for s in list(self._slippage_samples)[-20:]],
            },
            "reliability": {
                "execution_reliability_pct": round(self.execution_reliability, 2),
                "total_operations": self._total_operations,
                "successful_operations": self._successful_operations,
            },
            "issues": {
                "delayed_signals": self._delayed_signals,
                "stale_data_events": self._stale_events,
                "missed_opportunities": len(self._missed_opportunities),
                "recent_missed": [m.to_dict() for m in list(self._missed_opportunities)[-10:]],
            },
        }


_execution_quality: ExecutionQualityMonitor | None = None


def get_execution_quality() -> ExecutionQualityMonitor:
    global _execution_quality
    if _execution_quality is None:
        _execution_quality = ExecutionQualityMonitor()
    return _execution_quality
