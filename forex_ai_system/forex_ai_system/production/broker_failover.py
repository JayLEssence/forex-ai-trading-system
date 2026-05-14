from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory

settings = get_settings()

MAX_RETRIES = 5
BASE_DELAY = 2.0
MAX_DELAY = 60.0


class ProviderHealth:
    def __init__(self, name: str):
        self.name = name
        self.is_connected = False
        self.last_healthy: datetime | None = None
        self.last_failure: datetime | None = None
        self.failure_count = 0
        self.consecutive_failures = 0
        self.total_checks = 0
        self.avg_response_ms = 0.0

    def record_success(self, response_ms: float = 0):
        self.is_connected = True
        self.last_healthy = datetime.now(UTC)
        self.consecutive_failures = 0
        self.total_checks += 1
        self.avg_response_ms = (
            (self.avg_response_ms * (self.total_checks - 1) + response_ms) / self.total_checks
            if self.total_checks > 0
            else response_ms
        )

    def record_failure(self):
        self.is_connected = False
        self.last_failure = datetime.now(UTC)
        self.failure_count += 1
        self.consecutive_failures += 1
        self.total_checks += 1

    @property
    def health_status(self) -> str:
        if self.consecutive_failures >= 5:
            return "critical"
        if self.consecutive_failures >= 3:
            return "degraded"
        if self.is_connected:
            return "healthy"
        return "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "connected": self.is_connected,
            "status": self.health_status,
            "last_healthy": self.last_healthy.isoformat() if self.last_healthy else None,
            "last_failure": self.last_failure.isoformat() if self.last_failure else None,
            "failure_count": self.failure_count,
            "consecutive_failures": self.consecutive_failures,
            "avg_response_ms": round(self.avg_response_ms, 1),
        }


class BrokerFailover:
    def __init__(self):
        self.providers: dict[str, Any] = {
            "mt5": ProviderHealth("MetaTrader 5"),
            "yfinance": ProviderHealth("Yahoo Finance"),
            "simulated": ProviderHealth("Simulated Data"),
        }
        self._current_provider: str = "mt5"
        self._lock = asyncio.Lock()
        self._retry_task: asyncio.Task | None = None

    @property
    def current_provider_name(self) -> str:
        return self._current_provider

    async def start_health_monitor(self, interval_seconds: int = 60):
        self._retry_task = asyncio.create_task(
            self._health_loop(interval_seconds)
        )
        logger.info("Broker health monitor started")

    async def stop(self):
        if self._retry_task:
            self._retry_task.cancel()
            try:
                await self._retry_task
            except asyncio.CancelledError:
                pass

    async def _health_loop(self, interval: int):
        while True:
            try:
                await self._check_all_providers()
                await self._ensure_best_provider()
            except Exception as e:
                logger.warning(f"Health monitor error: {e}")
            await asyncio.sleep(interval)

    async def _check_all_providers(self):
        for name in ["mt5", "yfinance"]:
            try:
                provider = DataProviderFactory.create_provider(name)
                import time
                start = time.monotonic()
                healthy = await provider.health_check()
                elapsed = (time.monotonic() - start) * 1000
                if healthy:
                    self.providers[name].record_success(elapsed)
                else:
                    self.providers[name].record_failure()
            except Exception as e:
                self.providers[name].record_failure()
                logger.debug(f"Provider {name} health check failed: {e}")

        self.providers["simulated"].record_success(0)

    async def _ensure_best_provider(self):
        async with self._lock:
            preferred_order = ["mt5", "yfinance", "simulated"]
            current_idx = preferred_order.index(self._current_provider) if self._current_provider in preferred_order else 0

            for i in range(current_idx):
                if self.providers[preferred_order[i]].is_connected:
                    self._current_provider = preferred_order[i]
                    logger.info(f"Failover to superior provider: {preferred_order[i]}")
                    return

            for i in range(current_idx + 1, len(preferred_order)):
                if self.providers[preferred_order[i]].is_connected:
                    self._current_provider = preferred_order[i]
                    logger.warning(f"Failover to fallback provider: {preferred_order[i]}")
                    return

    async def get_provider(self) -> Any:
        return DataProviderFactory.create_provider(self._current_provider)

    async def execute_with_failover(
        self, operation: str, *args, **kwargs
    ) -> Any:
        last_error = None
        for attempt in range(MAX_RETRIES):
            try:
                provider = await self.get_provider()
                method = getattr(provider, operation, None)
                if method is None:
                    raise ValueError(f"Operation {operation} not supported")

                result = await method(*args, **kwargs)
                if result is not None:
                    self.providers[self._current_provider].record_success()
                    return result

                raise ValueError(f"{operation} returned None")

            except Exception as e:
                last_error = e
                self.providers[self._current_provider].record_failure()
                logger.warning(
                    f"Provider {self._current_provider} failed for {operation}: {e}"
                )

                should_switch = self.providers[self._current_provider].consecutive_failures >= 3
                if should_switch:
                    await self._ensure_best_provider()

                if attempt < MAX_RETRIES - 1:
                    delay = min(BASE_DELAY * (2 ** attempt), MAX_DELAY)
                    await asyncio.sleep(delay)

        raise last_error or RuntimeError(f"All providers failed for {operation}")

    def get_health_summary(self) -> dict[str, Any]:
        return {
            name: health.to_dict()
            for name, health in self.providers.items()
        }

    def get_overall_status(self) -> tuple[str, float]:
        scores = {
            "mt5": 100 if self.providers["mt5"].is_connected else 0,
            "yfinance": 80 if self.providers["yfinance"].is_connected else 0,
            "simulated": 50,
        }
        available = [s for s in scores.values() if s > 0]
        if not available:
            return "critical", 0
        best = max(scores, key=scores.get)
        if best == "mt5":
            return "healthy", 100
        elif best == "yfinance":
            return "degraded", 80
        return "fallback_only", 50
