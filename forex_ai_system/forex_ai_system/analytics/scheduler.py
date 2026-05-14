from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.analytics.live_validation_engine import LiveValidationEngine
from forex_ai_system.analytics.metrics_calculator import MetricsCalculator
from forex_ai_system.config import get_settings
from forex_ai_system.database.repositories.validation_repository import ValidationRepository

settings = get_settings()

EVALUATION_INTERVAL_SECONDS = 300
METRICS_SNAPSHOT_INTERVAL_SECONDS = 3600


class ValidationScheduler:
    def __init__(self, engine: LiveValidationEngine | None = None):
        self.engine = engine or LiveValidationEngine()
        self.repo = ValidationRepository()
        self.metrics = MetricsCalculator()
        self._task: asyncio.Task | None = None
        self._running = False
        self._evaluation_count = 0
        self._last_metrics_snapshot: datetime | None = None

    async def start(self):
        if self._running:
            logger.warning("Validation scheduler already running")
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("Validation scheduler started (every 5 min)")

    async def stop(self):
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info(f"Validation scheduler stopped. Total evaluations: {self._evaluation_count}")

    async def _run_loop(self):
        while self._running:
            try:
                evaluated = await self.engine.evaluate_pending_signals()
                if evaluated > 0:
                    self._evaluation_count += evaluated
                    logger.info(f"Validation scheduler: evaluated {evaluated} signals")

                now = datetime.now(UTC)
                if (self._last_metrics_snapshot is None
                        or (now - self._last_metrics_snapshot).total_seconds() >= METRICS_SNAPSHOT_INTERVAL_SECONDS):
                    await self._take_metrics_snapshot()
                    self._last_metrics_snapshot = now

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Validation scheduler cycle error: {e}")

            for _ in range(EVALUATION_INTERVAL_SECONDS):
                if not self._running:
                    break
                await asyncio.sleep(1)

    async def _take_metrics_snapshot(self):
        try:
            perf = await self.metrics.compute_performance(self.repo, symbol=None)
            if perf.get("total_signals", 0) == 0:
                return

            now = datetime.now(UTC)
            snap_data = {
                "symbol": None,
                "period_start": now,
                "period_end": now,
                "total_signals": perf.get("total_signals", 0),
                "win_count": perf.get("win_count", 0),
                "loss_count": perf.get("loss_count", 0),
                "neutral_count": perf.get("neutral_count", 0),
                "partial_count": perf.get("partial_count", 0),
                "win_rate": perf.get("win_rate", 0),
                "loss_rate": perf.get("loss_rate", 0),
                "avg_confidence": perf.get("avg_confidence", 0),
                "avg_edge_score": perf.get("avg_edge_strength", 0),
                "avg_return_per_signal": perf.get("avg_return_pct", 0),
                "profit_factor": perf.get("profit_factor", 0) or 0,
                "false_positive_rate": perf.get("false_positive_rate", 0),
                "fallback_signal_count": perf.get("fallback_signal_count", 0),
                "fallback_win_rate": perf.get("fallback_win_rate", 0) or 0,
                "edge_correlation": perf.get("edge_correlation", 0),
                "confidence_calibration_error": abs(perf.get("avg_confidence", 0) - perf.get("win_rate", 0)),
                "session_data": str(perf.get("session_accuracy", {})),
                "symbol_data": str(perf.get("symbol_accuracy", {})),
            }
            await self.repo.save_metrics_snapshot(snap_data)
            logger.debug(f"Validation metrics snapshot saved (win_rate={perf.get('win_rate', 0):.1%})")
        except Exception as e:
            logger.error(f"Failed to take metrics snapshot: {e}")

    async def get_status(self) -> dict[str, Any]:
        engine_status = await self.engine.get_status()
        return {
            "running": self._running,
            "evaluation_count": self._evaluation_count,
            "last_metrics_snapshot": self._last_metrics_snapshot.isoformat() if self._last_metrics_snapshot else None,
            **engine_status,
        }
