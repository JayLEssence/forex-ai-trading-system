from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pandas as pd
import pytest

from forex_ai_system.analytics.live_validation_engine import (
    LiveValidationEngine,
    _calc_excursion,
)


@pytest.fixture
def engine():
    eng = LiveValidationEngine()
    eng.repo = AsyncMock()
    eng.data_provider = AsyncMock()
    return eng


@pytest.fixture
def mock_signal_result():
    from forex_ai_system.ai_engine.signal_generator import SignalResult
    return SignalResult(
        symbol="EURUSD",
        direction="buy",
        confidence=0.75,
        entry_price=1.10500,
        stop_loss=1.10000,
        take_profit=1.11500,
        risk_reward_ratio=2.0,
        timeframe="1h",
        reason="Test signal",
        indicators_used=["rsi", "macd", "ema"],
        market_regime="trending",
        volatility_state="normal",
        ml_prediction=1.10600,
        ml_probability=0.65,
        sentiment_score=0.2,
        multi_timeframe_alignment={"1h": "bullish", "4h": "bullish"},
        strength="strong",
        edge_strength_score=75,
        explanation="Strong buy signal",
    )


@pytest.mark.asyncio
class TestLiveValidationEngine:
    async def test_capture_signal(self, engine, mock_signal_result):
        engine.repo.save_signal = AsyncMock(return_value=42)
        signal_uuid = await engine.capture_signal(mock_signal_result, "EURUSD", "1h")
        assert signal_uuid is not None
        assert len(signal_uuid) == 36
        engine.repo.save_signal.assert_awaited_once()

    async def test_capture_signal_handles_errors(self, engine, mock_signal_result):
        engine.repo.save_signal = AsyncMock(return_value=None)
        result = await engine.capture_signal(mock_signal_result, "EURUSD", "1h")
        assert result is not None

    async def test_capture_signal_without_symbol_timeframe(self, engine, mock_signal_result):
        engine.repo.save_signal = AsyncMock(return_value=1)
        signal_uuid = await engine.capture_signal(mock_signal_result)
        assert signal_uuid is not None
        call_kwargs = engine.repo.save_signal.call_args[0][0]
        assert call_kwargs["symbol"] == "EURUSD"
        assert call_kwargs["timeframe"] == "1h"

    async def test_evaluate_pending_signals_empty(self, engine):
        engine.repo.get_signals_needing_evaluation = AsyncMock(return_value=[])
        count = await engine.evaluate_pending_signals()
        assert count == 0

    async def test_evaluate_pending_signals_with_data(self, engine):
        signal_id = 1
        now = datetime.now(UTC)
        mock_signal = {
            "id": signal_id,
            "signal_uuid": str(uuid.uuid4()),
            "symbol": "EURUSD",
            "direction": "buy",
            "confidence": 0.75,
            "edge_strength_score": 70,
            "entry_price": 1.10500,
            "stop_loss": 1.10000,
            "take_profit": 1.11500,
            "generated_at": now - timedelta(hours=1),
            "timeframe": "1h",
        }
        engine.repo.get_signals_needing_evaluation = AsyncMock(return_value=[mock_signal])
        dates = pd.date_range(start=now - timedelta(hours=2), periods=3, freq="1h")
        engine.data_provider.get_rates = AsyncMock(return_value=pd.DataFrame(
            {
                "open": [1.10500, 1.10600, 1.10700],
                "high": [1.10600, 1.10800, 1.10900],
                "low": [1.10400, 1.10500, 1.10600],
                "close": [1.10550, 1.10700, 1.10800],
                "volume": [1000, 1100, 1200],
            },
            index=dates,
        ))
        engine.repo.save_result = AsyncMock(return_value=1)
        count = await engine.evaluate_pending_signals()
        assert count > 0

    async def test_classify_outcome_correct(self, engine):
        result = engine._classify_outcome("buy", True, 0.02, 0.01, 0.01)
        assert result == "correct"

    async def test_classify_outcome_incorrect(self, engine):
        result = engine._classify_outcome("buy", False, 0.005, 0.02, -0.01)
        assert result == "incorrect"

    async def test_classify_outcome_partial(self, engine):
        result = engine._classify_outcome("buy", False, 0.02, 0.015, -0.005)
        assert result == "partial_success"

    async def test_classify_outcome_neutral_direction(self, engine):
        result = engine._classify_outcome("neutral", False, 0, 0, 0.002)
        assert result == "neutral"

    async def test_get_status(self, engine):
        status = await engine.get_status()
        assert status["engine_active"] is True
        assert "captured_signals" in status
        assert "evaluation_intervals_minutes" in status

    async def test_get_signals(self, engine):
        engine.repo.get_signals = AsyncMock(return_value=([], 0))
        result = await engine.get_signals(limit=50)
        assert result["total"] == 0
        assert result["limit"] == 50


def test_calc_excursion_buy_favorable():
    prices = pd.DataFrame({"high": [1.10600, 1.10800, 1.11000], "low": [1.10400, 1.10500, 1.10600]})
    result = _calc_excursion(prices, 1.10500, "buy", favorable=True)
    assert result > 0


def test_calc_excursion_sell_favorable():
    prices = pd.DataFrame({"high": [1.10600, 1.10500, 1.10400], "low": [1.10400, 1.10300, 1.10200]})
    result = _calc_excursion(prices, 1.10500, "sell", favorable=True)
    assert result > 0


def test_calc_excursion_empty():
    prices = pd.DataFrame({"high": [], "low": []})
    result = _calc_excursion(prices, 1.10500, "buy", favorable=True)
    assert result == 0.0
