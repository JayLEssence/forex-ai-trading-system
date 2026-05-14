from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class ComponentStatus(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    FAILED = "failed"
    NOT_INITIALIZED = "not_initialized"


DEGRADATION_MATRIX: dict[str, dict[str, Any]] = {
    "database": {
        "description": "PostgreSQL database for persistent storage",
        "healthy": "All CRUD operations, historical queries, analytics",
        "degraded": "Read-only mode, no trade logging, in-memory fallback for sessions",
        "failed": "Demo mode: no persistence, all state in memory, signals via cache",
        "max_retry_seconds": 300,
    },
    "mt5_broker": {
        "description": "MetaTrader 5 for live market data and trade execution",
        "healthy": "Real-time prices, live orders, full MT5 account access",
        "degraded": "1-minute delayed prices via YFinance, demo simulation for orders",
        "failed": "Simulated data (GBM), paper trading only, no real execution",
        "max_retry_seconds": 60,
    },
    "redis_cache": {
        "description": "Redis for caching, rate limiting, Celery broker",
        "healthy": "Full caching, distributed rate limiting, async task queue",
        "degraded": "In-memory cache fallback, local rate limiting, no task queue",
        "failed": "No caching, basic rate limiting, synchronous operations",
        "max_retry_seconds": 120,
    },
    "telegram_bot": {
        "description": "Telegram bot for user interaction",
        "healthy": "All commands, inline keyboards, notifications, alerts",
        "degraded": "Command-only mode, no push notifications, polling fallback",
        "failed": "No Telegram access, REST API and web chat only",
        "max_retry_seconds": 30,
    },
    "ml_models": {
        "description": "ML models for AI signal generation",
        "healthy": "LSTM + Ensemble + Online SGD predictions active",
        "degraded": "Ensemble only (LSTM unavailable), fallback active",
        "failed": "Pure technical analysis (SMA/RSI/BB), no ML predictions",
        "max_retry_seconds": 600,
    },
    "news_sentiment": {
        "description": "News aggregation and sentiment analysis",
        "healthy": "Multi-source news, VADER + TextBlob sentiment",
        "degraded": "Single source, basic sentiment only",
        "failed": "No news or sentiment in signals",
        "max_retry_seconds": 120,
    },
    "prometheus_monitoring": {
        "description": "Prometheus metrics and monitoring",
        "healthy": "Full metrics, request tracking, custom gauges",
        "degraded": "Basic request metrics only",
        "failed": "No monitoring, logging-only diagnostics",
        "max_retry_seconds": 60,
    },
}


@dataclass
class ComponentState:
    name: str
    status: ComponentStatus = ComponentStatus.NOT_INITIALIZED
    last_healthy: datetime | None = None
    last_failure: datetime | None = None
    failure_count: int = 0
    consecutive_failures: int = 0
    degradation_level: int = 0
    message: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class GracefulDegradation:
    def __init__(self):
        self.components: dict[str, ComponentState] = {
            name: ComponentState(name=name) for name in DEGRADATION_MATRIX
        }

    def set_healthy(self, component: str, message: str = "", **metadata):
        if component not in self.components:
            return
        state = self.components[component]
        state.status = ComponentStatus.HEALTHY
        state.last_healthy = datetime.now(UTC)
        state.consecutive_failures = 0
        state.degradation_level = 0
        state.message = message or "Component healthy"
        state.metadata.update(metadata)

    def set_degraded(self, component: str, message: str = "", level: int = 1, **metadata):
        if component not in self.components:
            return
        state = self.components[component]
        state.status = ComponentStatus.DEGRADED
        state.last_failure = datetime.now(UTC)
        state.consecutive_failures += 1
        state.degradation_level = level
        state.message = message or "Component degraded"
        state.metadata.update(metadata)

    def set_failed(self, component: str, message: str = "", **metadata):
        if component not in self.components:
            return
        state = self.components[component]
        state.status = ComponentStatus.FAILED
        state.last_failure = datetime.now(UTC)
        state.failure_count += 1
        state.consecutive_failures += 1
        state.degradation_level = 2
        state.message = message or "Component failed"
        state.metadata.update(metadata)

    def get_component(self, name: str) -> ComponentState | None:
        return self.components.get(name)

    def get_impact(self, component: str) -> dict[str, str]:
        info = DEGRADATION_MATRIX.get(component, {})
        state = self.components.get(component)
        if state is None:
            return {"description": "Unknown component", "impact": "unknown"}
        level_map = {
            ComponentStatus.HEALTHY: info.get("healthy", "Full functionality"),
            ComponentStatus.DEGRADED: info.get("degraded", "Limited functionality"),
            ComponentStatus.FAILED: info.get("failed", "No functionality"),
            ComponentStatus.NOT_INITIALIZED: info.get("degraded", "Not yet initialized"),
        }
        return {
            "description": info.get("description", ""),
            "impact": level_map.get(state.status, "Unknown"),
        }

    def is_operational(self, component: str) -> bool:
        state = self.components.get(component)
        if state is None:
            return False
        return state.status in (ComponentStatus.HEALTHY, ComponentStatus.DEGRADED)

    def get_overall_status(self) -> tuple[str, str]:
        status_counts: dict[ComponentStatus, int] = {}
        for state in self.components.values():
            status_counts[state.status] = status_counts.get(state.status, 0) + 1

        total = len(self.components)
        healthy = status_counts.get(ComponentStatus.HEALTHY, 0)
        degraded = status_counts.get(ComponentStatus.DEGRADED, 0)
        failed = status_counts.get(ComponentStatus.FAILED, 0)

        if healthy == total:
            return "healthy", "All systems operational"
        if failed == 0 and degraded == 0:
            return "healthy", "All systems operational"
        if failed == 0:
            return "degraded", f"{degraded} component(s) degraded: {self._degraded_names()}"
        if failed > 0 and healthy == 0:
            return "critical", f"{failed} component(s) failed: {self._failed_names()}"
        return "degraded", f"{failed} failed, {degraded} degraded: {self._failed_names()}"

    def _degraded_names(self) -> str:
        return ", ".join(
            s.name for s in self.components.values()
            if s.status == ComponentStatus.DEGRADED
        )

    def _failed_names(self) -> str:
        return ", ".join(
            s.name for s in self.components.values()
            if s.status == ComponentStatus.FAILED
        )

    def summary(self) -> dict[str, Any]:
        status, message = self.get_overall_status()
        return {
            "overall_status": status,
            "overall_message": message,
            "components": {
                name: {
                    "status": state.status.value,
                    "degradation_level": state.degradation_level,
                    "message": state.message,
                    "last_healthy": state.last_healthy.isoformat() if state.last_healthy else None,
                    "last_failure": state.last_failure.isoformat() if state.last_failure else None,
                    "failure_count": state.failure_count,
                    "impact": self.get_impact(name).get("impact", ""),
                }
                for name, state in self.components.items()
            },
            "timestamp": datetime.now(UTC).isoformat(),
        }
