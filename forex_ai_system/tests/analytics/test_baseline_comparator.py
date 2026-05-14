from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from forex_ai_system.analytics.baseline_comparator import (
    BaselineComparator,
    ComparisonResult,
    StrategyMetrics,
    _to_metrics,
)
from forex_ai_system.backtesting.engine import BacktestResult, BacktestTrade


@pytest.fixture
def mock_df():
    dates = pd.date_range("2024-01-01", periods=200, freq="h")
    return pd.DataFrame(
        {
            "open": np.random.uniform(1.05, 1.10, 200),
            "high": np.random.uniform(1.06, 1.11, 200),
            "low": np.random.uniform(1.04, 1.09, 200),
            "close": np.random.uniform(1.05, 1.10, 200),
            "volume": np.random.randint(1000, 10000, 200),
        },
        index=dates,
    )


@pytest.fixture
def mock_backtest_result():
    return BacktestResult(
        total_trades=50,
        winning_trades=30,
        losing_trades=20,
        win_rate=0.6,
        total_profit=1500.0,
        total_loss=800.0,
        net_profit=700.0,
        profit_factor=1.875,
        sharpe_ratio=1.2,
        sortino_ratio=1.5,
        max_drawdown_percent=8.5,
        expected_payoff=14.0,
        average_bars_held=12,
        total_return_percent=7.0,
        average_win=50.0,
        average_loss=40.0,
        equity_curve=[10000, 10100, 10200, 10050],
        drawdown_curve=[0, -1, -2, -1.5],
    )


@pytest.fixture
def comparator():
    with (
        patch("forex_ai_system.analytics.baseline_comparator.BacktestEngine")
        as mock_engine_cls,
        patch(
            "forex_ai_system.analytics.baseline_comparator.TechnicalIndicatorCalculator"
        ) as mock_ind_cls,
    ):
        mock_engine = AsyncMock()
        mock_engine_cls.return_value = mock_engine
        mock_ind_cls.return_value = MagicMock()
        comp = BaselineComparator()
        comp.engine = mock_engine
        yield comp


class TestStrategyMetrics:
    def test_default_values(self):
        m = StrategyMetrics()
        assert m.total_trades == 0
        assert m.win_rate == 0.0
        assert m.equity_curve == []


class TestToMetrics:
    def test_conversion(self, mock_backtest_result):
        m = _to_metrics(mock_backtest_result)
        assert m.total_trades == 50
        assert m.win_rate == 0.6
        assert m.profit_factor == 1.875
        assert m.net_profit == 700.0
        assert m.equity_curve == [10000, 10100, 10200, 10050]

    def test_with_false_signal_trade(self):
        bt = BacktestResult(
            total_trades=4,
            trades=[
                BacktestTrade(
                    entry_time=pd.Timestamp("2024-01-01"),
                    exit_time=pd.Timestamp("2024-01-02"),
                    symbol="EURUSD",
                    direction="buy",
                    entry_price=1.10,
                    exit_price=1.11,
                    volume=0.1,
                    exit_reason="false_signal",
                ),
            ],
        )
        m = _to_metrics(bt)
        assert m.false_signal_rate == 0.25

    def test_zero_trades(self):
        bt = BacktestResult()
        m = _to_metrics(bt)
        assert m.false_signal_rate == 0


class TestComparatorStrategies:
    def test_ai_strategy_hold(self, comparator, mock_df):
        comparator.indicator_calc.calculate_all.return_value = {
            "signals": {},
            "summary": {"overall_signal": "neutral"},
            "rsi": 50,
            "atr": 0.001,
        }
        result = comparator._ai_strategy(mock_df)
        assert result["action"] == "hold"

    def test_ai_strategy_buy(self, comparator, mock_df):
        comparator.indicator_calc.calculate_all.return_value = {
            "signals": {"ema": "buy", "rsi": "buy"},
            "summary": {"overall_signal": "buy"},
            "rsi": 40,
            "ema_signal": "buy",
            "adx": 30,
            "bb_signal": "neutral",
            "atr": 0.002,
        }
        result = comparator._ai_strategy(mock_df)
        assert result["action"] == "buy"
        assert result["confidence"] >= 0.5

    def test_ai_strategy_sell(self, comparator, mock_df):
        comparator.indicator_calc.calculate_all.return_value = {
            "signals": {"macd": "sell", "rsi": "sell"},
            "summary": {"overall_signal": "sell"},
            "rsi": 60,
            "ema_signal": "sell",
            "adx": 35,
            "bb_signal": "sell",
            "atr": 0.002,
        }
        result = comparator._ai_strategy(mock_df)
        assert result["action"] == "sell"
        assert result["confidence"] >= 0.5

    def test_ai_strategy_low_confidence(self, comparator, mock_df):
        comparator.indicator_calc.calculate_all.return_value = {
            "signals": {"ema": "buy"},
            "summary": {"overall_signal": "neutral"},
            "rsi": 50,
            "ema_signal": "neutral",
            "adx": 15,
            "bb_signal": "neutral",
            "atr": 0.001,
        }
        result = comparator._ai_strategy(mock_df)
        assert result["action"] == "hold"

    def test_sma_crossover_buy(self, comparator, mock_df):
        df = mock_df.copy()
        df["close"] = np.linspace(1.05, 1.10, 200)
        df.loc[df.index[-20:], "close"] = np.linspace(1.06, 1.12, 20)
        result = comparator._sma_crossover_strategy(df)
        assert result["action"] in ("buy", "hold")

    def test_sma_crossover_hold_short_data(self, comparator):
        df = pd.DataFrame({"close": [1.05] * 10})
        result = comparator._sma_crossover_strategy(df)
        assert result["action"] == "hold"

    def test_rsi_buy(self, comparator, mock_df):
        comparator.indicator_calc.calculate_all.return_value = {"rsi": 25, "atr": 0.001}
        result = comparator._rsi_strategy(mock_df)
        assert result["action"] == "buy"

    def test_rsi_sell(self, comparator, mock_df):
        comparator.indicator_calc.calculate_all.return_value = {"rsi": 75, "atr": 0.001}
        result = comparator._rsi_strategy(mock_df)
        assert result["action"] == "sell"

    def test_rsi_hold(self, comparator, mock_df):
        comparator.indicator_calc.calculate_all.return_value = {"rsi": 50, "atr": 0.001}
        result = comparator._rsi_strategy(mock_df)
        assert result["action"] == "hold"

    def test_bollinger_buy(self, comparator, mock_df):
        val = {"bb_signal": "buy", "bb_position": 0.02, "atr": 0.001}
        comparator.indicator_calc.calculate_all.return_value = val
        result = comparator._bollinger_strategy(mock_df)
        assert result["action"] == "buy"

    def test_bollinger_sell(self, comparator, mock_df):
        val = {"bb_signal": "sell", "bb_position": 0.98, "atr": 0.001}
        comparator.indicator_calc.calculate_all.return_value = val
        result = comparator._bollinger_strategy(mock_df)
        assert result["action"] == "sell"

    def test_bollinger_hold(self, comparator, mock_df):
        val = {"bb_signal": "neutral", "bb_position": 0.5, "atr": 0.001}
        comparator.indicator_calc.calculate_all.return_value = val
        result = comparator._bollinger_strategy(mock_df)
        assert result["action"] == "hold"

    def test_buy_and_hold_short_data(self, comparator):
        df = pd.DataFrame({"close": [1.05] * 50})
        result = comparator._buy_and_hold_strategy(df)
        assert result["action"] == "hold"

    def test_buy_and_hold_entry(self, comparator):
        df = pd.DataFrame({"close": [1.05] * 60})
        result = comparator._buy_and_hold_strategy(df)
        assert result["action"] == "buy"

    def test_random_strategy(self, comparator, mock_df):
        results = set()
        for _ in range(20):
            r = comparator._random_strategy(mock_df)
            results.add(r["action"])
        assert "hold" in results

    def test_calc_atr(self, comparator, mock_df):
        atr = comparator._calc_atr(mock_df)
        assert atr > 0

    def test_calc_atr_empty(self, comparator):
        df = pd.DataFrame({"high": [], "low": [], "close": []})
        assert comparator._calc_atr(df) == 0.001

    def test_ai_strategy_exception(self, comparator, mock_df):
        comparator.indicator_calc.calculate_all.side_effect = ValueError("boom")
        result = comparator._ai_strategy(mock_df)
        assert result["action"] == "hold"


@pytest.mark.asyncio
class TestRunComparison:
    async def test_run_comparison_success(self, comparator, mock_backtest_result):
        comparator.engine.run = AsyncMock(return_value=mock_backtest_result)
        df = pd.DataFrame({"close": [1.0]})
        comparator.engine._load_historical_data = AsyncMock(return_value=df)
        result = await comparator.run_comparison("EURUSD", "1h", 90, 10000)
        assert isinstance(result, ComparisonResult)
        assert result.symbol == "EURUSD"
        assert result.timeframe == "1h"
        assert len(result.strategies) == 6
        assert result.best_strategy != ""

    async def test_run_comparison_no_data(self, comparator):
        comparator.engine._load_historical_data = AsyncMock(return_value=None)
        with pytest.raises(ValueError, match="No historical data"):
            await comparator.run_comparison("EURUSD")


class TestStatisticalAnalysis:
    def test_statistical_tests_insufficient_data(self, comparator):
        strategies = {"ai_signal_engine": StrategyMetrics(total_trades=1)}
        tests = comparator._run_statistical_tests(strategies)
        assert len(tests) == 1
        assert "Insufficient AI trades" in tests[0].interpretation

    def test_statistical_tests_with_data(self, comparator):
        ai_metrics = StrategyMetrics(
            total_trades=20,
            total_return_pct=10.0,
            equity_curve=[100, 101, 102, 103, 104, 105, 106],
        )
        baseline = StrategyMetrics(
            total_trades=20,
            total_return_pct=5.0,
            equity_curve=[100, 100.5, 101, 101.5, 102, 102.5, 103],
        )
        strategies = {
            "ai_signal_engine": ai_metrics,
            "sma_crossover": baseline,
        }
        tests = comparator._run_statistical_tests(strategies)
        assert len(tests) >= 1

    def test_bootstrap_test(self, comparator):
        ai = StrategyMetrics(total_trades=20, total_return_pct=15.0)
        strategies = {
            "ai_signal_engine": ai,
            "sma": StrategyMetrics(total_trades=10, total_return_pct=5.0),
            "rsi": StrategyMetrics(total_trades=10, total_return_pct=3.0),
        }
        result = comparator._bootstrap_test(ai, strategies)
        assert result is not None
        assert result.test_name == "bootstrap_superiority"

    def test_bootstrap_no_baselines(self, comparator):
        ai = StrategyMetrics(total_trades=20, total_return_pct=15.0)
        result = comparator._bootstrap_test(ai, {"ai_signal_engine": ai})
        assert result is None

    def test_find_best(self, comparator):
        strategies = {
            "sma": StrategyMetrics(
                total_trades=10, sharpe_ratio=1.5, win_rate=0.6,
                profit_factor=2.0, max_drawdown_pct=10,
            ),
            "rsi": StrategyMetrics(
                total_trades=10, sharpe_ratio=0.5, win_rate=0.4,
                profit_factor=1.2, max_drawdown_pct=20,
            ),
        }
        best = comparator._find_best(strategies)
        assert best == "sma"

    def test_find_best_no_trades(self, comparator):
        strategies = {
            "sma": StrategyMetrics(total_trades=0),
            "rsi": StrategyMetrics(total_trades=0),
        }
        assert comparator._find_best(strategies) == ""

    def test_rank_ai_top(self, comparator):
        strategies = {
            "ai_signal_engine": StrategyMetrics(
                total_trades=10, sharpe_ratio=2.0, win_rate=0.7,
                profit_factor=3.0, max_drawdown_pct=5,
            ),
            "sma": StrategyMetrics(
                total_trades=10, sharpe_ratio=0.5, win_rate=0.4,
                profit_factor=1.2, max_drawdown_pct=20,
            ),
        }
        assert comparator._rank_ai(strategies) == 1

    def test_rank_ai_missing(self, comparator):
        assert comparator._rank_ai({}) == 999

    def test_check_ai_superiority_false(self, comparator):
        strategies = {"ai_signal_engine": StrategyMetrics(total_trades=0)}
        assert comparator._check_ai_superiority(strategies) is False


class TestCompositeScore:
    def test_composite_score(self, comparator):
        m = StrategyMetrics(
            total_trades=10, sharpe_ratio=1.5, win_rate=0.6,
            profit_factor=2.0, max_drawdown_pct=10,
        )
        score = comparator._composite_score(m)
        assert score > 0

    def test_composite_score_no_trades(self, comparator):
        m = StrategyMetrics(total_trades=0)
        assert comparator._composite_score(m) == -float("inf")
