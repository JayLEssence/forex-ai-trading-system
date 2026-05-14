from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from forex_ai_system.analytics.metrics_calculator import MetricsCalculator


@pytest.fixture
def calculator():
    return MetricsCalculator()


@pytest.fixture
def mock_repo():
    repo = AsyncMock()
    repo.get_all_symbols = AsyncMock(return_value=["EURUSD", "GBPUSD"])
    return repo


class TestMetricsCalculator:
    @pytest.mark.asyncio
    async def test_compute_performance_no_data(self, calculator, mock_repo):
        mock_repo.get_signals = AsyncMock(return_value=([], 0))
        perf = await calculator.compute_performance(mock_repo)
        assert perf["total_signals"] == 0

    @pytest.mark.asyncio
    async def test_compute_performance_with_mixed_outcomes(self, calculator, mock_repo):
        mock_repo.get_signals = AsyncMock(return_value=(self._sample_results(10), 10))
        perf = await calculator.compute_performance(mock_repo)
        assert perf["total_signals"] > 0
        assert perf["win_rate"] >= 0
        assert perf["loss_rate"] >= 0

    @pytest.mark.asyncio
    async def test_compute_performance_all_wins(self, calculator, mock_repo):
        mock_repo.get_signals = AsyncMock(return_value=(self._sample_results(10, all_wins=True), 10))
        perf = await calculator.compute_performance(mock_repo)
        assert perf["win_rate"] == 1.0

    @pytest.mark.asyncio
    async def test_compute_performance_all_losses(self, calculator, mock_repo):
        mock_repo.get_signals = AsyncMock(return_value=(self._sample_results(10, all_losses=True), 10))
        perf = await calculator.compute_performance(mock_repo)
        assert perf["loss_rate"] == 1.0
        assert perf["win_rate"] == 0.0

    @pytest.mark.asyncio
    async def test_compute_dashboard(self, calculator, mock_repo):
        mock_repo.get_signals = AsyncMock(return_value=(self._sample_results(5), 5))
        mock_repo.get_edge_score_analysis = AsyncMock(return_value={"40-59": {"total": 5, "correct": 3, "incorrect": 1, "neutral": 1, "win_rate": 0.6}})
        dashboard = await calculator.compute_dashboard(mock_repo)
        assert "global_metrics" in dashboard
        assert "edge_score_analysis" in dashboard
        assert "recent_signals" in dashboard
        assert dashboard["total_signals_tracked"] == 5

    def test_empty_metrics(self, calculator):
        empty = calculator._empty_metrics()
        assert empty["total_signals"] == 0
        assert empty["win_rate"] == 0
        assert "message" in empty

    def test_correlate_short_input(self, calculator):
        result = calculator._correlate([1], [2])
        assert result == 0.0

    def test_correlate_valid(self, calculator):
        result = calculator._correlate([1, 2, 3, 4, 5], [1, 2, 3, 4, 5])
        assert abs(result - 1.0) < 0.001

    def _make_signal(self, signal_id: int, direction: str = "buy", outcome: str = "correct", confidence: float = 0.7, edge: int = 50):
        from datetime import UTC, datetime, timedelta
        return {
            "id": signal_id,
            "symbol": "EURUSD",
            "direction": direction,
            "confidence": confidence,
            "edge_strength_score": edge,
            "overall_outcome": outcome,
            "decision_method": "ml_primary",
            "generated_at": datetime.now(UTC) - timedelta(hours=signal_id),
            "outcomes": (
                [{"outcome": outcome, "price_change_pct": 0.005}]
                if outcome != "pending"
                else []
            ),
        }

    def _sample_results(self, count: int, all_wins: bool = False, all_losses: bool = False):
        results = []
        for i in range(count):
            if all_wins:
                outcome = "correct"
            elif all_losses:
                outcome = "incorrect"
            else:
                outcome = ["correct", "correct", "incorrect", "neutral", "partial_success"][i % 5]
            results.append(self._make_signal(i, outcome=outcome))
        return results
