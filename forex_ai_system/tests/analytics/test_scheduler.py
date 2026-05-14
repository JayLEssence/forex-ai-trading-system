from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from forex_ai_system.analytics.scheduler import ValidationScheduler


@pytest.fixture
def scheduler():
    engine = AsyncMock()
    engine.evaluate_pending_signals = AsyncMock(return_value=5)
    engine.get_status = AsyncMock(return_value={
        "captured_signals": 10,
        "engine_active": True,
        "evaluation_intervals_minutes": [15, 30, 60, 240],
    })
    sched = ValidationScheduler(engine=engine)
    sched.repo = AsyncMock()
    sched.repo.save_metrics_snapshot = AsyncMock(return_value=1)
    return sched


@pytest.mark.asyncio
class TestValidationScheduler:
    async def test_start_stop(self, scheduler):
        assert scheduler._running is False
        await scheduler.start()
        assert scheduler._running is True
        assert scheduler._task is not None
        await scheduler.stop()
        assert scheduler._running is False

    async def test_start_twice(self, scheduler):
        await scheduler.start()
        await scheduler.start()
        assert scheduler._running is True
        await scheduler.stop()

    async def test_get_status(self, scheduler):
        await scheduler.start()
        status = await scheduler.get_status()
        assert status["running"] is True
        assert "evaluation_count" in status
        assert "captured_signals" in status
        await scheduler.stop()

    async def test_take_metrics_snapshot_no_data(self, scheduler):
        scheduler.repo.get_signals = AsyncMock(return_value=([], 0))
        with patch.object(scheduler.metrics, 'compute_performance', AsyncMock(return_value={"total_signals": 0})):
            await scheduler._take_metrics_snapshot()
            scheduler.repo.save_metrics_snapshot.assert_not_awaited()

    async def test_take_metrics_snapshot_with_data(self, scheduler):
        perf = {
            "total_signals": 10,
            "win_count": 6,
            "loss_count": 2,
            "neutral_count": 1,
            "partial_count": 1,
            "win_rate": 0.6,
            "loss_rate": 0.2,
            "avg_confidence": 0.7,
            "avg_edge_strength": 60,
            "avg_return_pct": 0.5,
            "profit_factor": 2.0,
            "false_positive_rate": 0.1,
            "fallback_signal_count": 0,
            "fallback_win_rate": None,
            "edge_correlation": 0.3,
            "session_accuracy": {},
            "symbol_accuracy": {},
        }
        with patch.object(scheduler.metrics, 'compute_performance', AsyncMock(return_value=perf)):
            await scheduler._take_metrics_snapshot()
            scheduler.repo.save_metrics_snapshot.assert_awaited_once()

    async def test_evaluate_pending_signals_called(self, scheduler):
        await scheduler.start()
        await asyncio.sleep(0.01)
        scheduler.engine.evaluate_pending_signals.assert_awaited()
        await scheduler.stop()
