from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pandas as pd
import pytest

from forex_ai_system.analytics.live_validation_engine import (
    EVALUATION_INTERVALS_MINUTES,
    LiveValidationEngine,
)
from forex_ai_system.analytics.metrics_calculator import MetricsCalculator
from forex_ai_system.database.models.validation import SignalOutcome


@pytest.mark.asyncio
class TestHistoricalReplay:
    """Simulate historical signal capture and evaluation to verify the pipeline end-to-end."""

    async def test_replay_signals_through_engine(self):
        engine = LiveValidationEngine()
        engine.repo = AsyncMock()
        engine.data_provider = AsyncMock()
        engine.metrics = MetricsCalculator()

        now = datetime.now(UTC)
        signals = []
        for i in range(20):
            sig = {
                "id": i + 1,
                "signal_uuid": str(uuid.uuid4()),
                "symbol": "EURUSD",
                "timeframe": "1h",
                "direction": "buy" if i % 3 != 0 else "sell",
                "confidence": 0.5 + (i % 5) * 0.1,
                "edge_strength_score": 30 + (i % 7) * 10,
                "entry_price": 1.10500,
                "stop_loss": 1.10000,
                "take_profit": 1.11500,
                "generated_at": now - timedelta(hours=i + 1),
            }
            signals.append(sig)

        engine.repo.get_signals_needing_evaluation = AsyncMock(return_value=signals)

        dates = pd.date_range(start=now - timedelta(hours=100), periods=100, freq="1h")
        df = pd.DataFrame(
            {
                "open": [1.10500 + j * 0.0001 for j in range(100)],
                "high": [1.10550 + j * 0.0002 for j in range(100)],
                "low": [1.10450 + j * 0.0001 for j in range(100)],
                "close": [1.10500 + j * 0.00015 for j in range(100)],
                "volume": [1000 + j * 10 for j in range(100)],
            },
            index=dates,
        )
        engine.data_provider.get_rates = AsyncMock(return_value=df)
        engine.repo.save_result = AsyncMock(return_value=1)

        count = 0
        for interval in EVALUATION_INTERVALS_MINUTES:
            engine.repo.get_signals_needing_evaluation = AsyncMock(return_value=signals)
            c = await engine.evaluate_pending_signals()
            count = c

        assert count > 0

    async def test_metrics_from_replayed_data(self):
        calculator = MetricsCalculator()
        repo = AsyncMock()
        now = datetime.now(UTC)

        total = 50
        signals = []
        for i in range(total):
            outcome = ["correct", "correct", "correct", "incorrect", "neutral"][i % 5]
            signals.append({
                "id": i + 1,
                "symbol": "EURUSD",
                "direction": "buy",
                "confidence": 0.7,
                "edge_strength_score": 60,
                "overall_outcome": outcome,
                "decision_method": "ml_primary",
                "generated_at": now - timedelta(hours=i + 1),
                "outcomes": [{"outcome": outcome, "price_change_pct": 0.003}],
            })

        repo.get_signals = AsyncMock(return_value=(signals, total))
        repo.get_all_symbols = AsyncMock(return_value=["EURUSD"])
        repo.get_edge_score_analysis = AsyncMock(return_value={
            "40-59": {"total": 50, "correct": 30, "incorrect": 10, "neutral": 10, "win_rate": 0.6},
        })

        perf = await calculator.compute_performance(repo)
        assert perf["total_signals"] == total
        assert 0.5 <= perf["win_rate"] <= 0.8
        assert perf["total_signals"] > 0

        dashboard = await calculator.compute_dashboard(repo)
        assert dashboard["global_metrics"]["total_signals"] > 0
        assert dashboard["total_signals_tracked"] == total

    async def test_edge_analysis_correlation(self):
        repo = AsyncMock()
        repo.get_edge_score_analysis = AsyncMock(return_value={
            "0-19": {"total": 5, "correct": 1, "incorrect": 3, "neutral": 1, "win_rate": 0.2},
            "20-39": {"total": 10, "correct": 3, "incorrect": 4, "neutral": 3, "win_rate": 0.3},
            "40-59": {"total": 20, "correct": 10, "incorrect": 5, "neutral": 5, "win_rate": 0.5},
            "60-79": {"total": 15, "correct": 10, "incorrect": 3, "neutral": 2, "win_rate": 0.667},
            "80-100": {"total": 5, "correct": 4, "incorrect": 1, "neutral": 0, "win_rate": 0.8},
        })

        analysis = await repo.get_edge_score_analysis()
        buckets = sorted(analysis.keys())
        assert buckets == ["0-19", "20-39", "40-59", "60-79", "80-100"]
        win_rates = [analysis[b]["win_rate"] for b in buckets]
        assert win_rates == sorted(win_rates)

    async def test_outcome_classification_consistency(self):
        engine = LiveValidationEngine()
        test_cases = [
            ("buy", True, 0.02, 0.01, 0.01, SignalOutcome.CORRECT.value),
            ("buy", False, 0.005, 0.02, -0.01, SignalOutcome.INCORRECT.value),
            ("sell", True, 0.02, 0.01, -0.01, SignalOutcome.CORRECT.value),
            ("sell", False, 0.01, 0.02, 0.01, SignalOutcome.INCORRECT.value),
            ("neutral", False, 0, 0, 0.002, SignalOutcome.NEUTRAL.value),
            ("buy", False, 0.02, 0.015, -0.005, SignalOutcome.PARTIAL_SUCCESS.value),
            ("buy", True, 0.01, 0.02, 0.005, SignalOutcome.PARTIAL_SUCCESS.value),
        ]
        for direction, correct_move, max_fav, max_adv, price_change, expected in test_cases:
            result = engine._classify_outcome(direction, correct_move, max_fav, max_adv, price_change)
            assert result == expected, (
                f"Expected {expected} for direction={direction}, correct={correct_move}, "
                f"max_fav={max_fav}, max_adv={max_adv}, change={price_change} — got {result}"
            )
