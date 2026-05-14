from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from forex_ai_system.analytics.attribution_report import (
    EDGE_BUCKETS,
    REGIME_KEYS,
    SESSION_KEYS,
    AttributionAnalyzer,
    AttributionReport,
    SegmentComparison,
    SegmentMetrics,
    _edge_bucket,
    _segment_trades,
    to_json_serializable,
)
from forex_ai_system.backtesting.engine import (
    MARKET_REGIME_HIGH_VOL,
    MARKET_REGIME_LOW_VOL,
    MARKET_REGIME_RANGING,
    MARKET_REGIME_TRENDING,
    TRADING_SESSION_ASIAN,
    TRADING_SESSION_LONDON,
    TRADING_SESSION_NEWYORK,
    BacktestResult,
    BacktestTrade,
    classify_market_regime,
    classify_trading_session,
)


def _make_trade(
    profit: float = 10.0,
    session: str = TRADING_SESSION_LONDON,
    regime: str = MARKET_REGIME_TRENDING,
    confidence: float = 0.7,
) -> BacktestTrade:
    return BacktestTrade(
        entry_time=datetime(2024, 1, 1, 12, 0),
        exit_time=datetime(2024, 1, 1, 14, 0),
        symbol="EURUSD",
        direction="buy",
        entry_price=1.10,
        exit_price=1.10 + profit / 100000,
        volume=0.1,
        profit_loss=profit,
        trading_session=session,
        market_regime=regime,
        signal_confidence=confidence,
    )


class TestClassifyTradingSession:
    def test_asian(self):
        assert classify_trading_session(datetime(2024, 1, 1, 3, 0)) == TRADING_SESSION_ASIAN

    def test_london(self):
        assert classify_trading_session(datetime(2024, 1, 1, 10, 0)) == TRADING_SESSION_LONDON

    def test_newyork(self):
        assert classify_trading_session(datetime(2024, 1, 1, 20, 0)) == TRADING_SESSION_NEWYORK

    def test_boundary_asian_london(self):
        assert classify_trading_session(datetime(2024, 1, 1, 8, 0)) == TRADING_SESSION_LONDON

    def test_boundary_london_newyork(self):
        assert classify_trading_session(datetime(2024, 1, 1, 16, 0)) == TRADING_SESSION_NEWYORK


class TestClassifyMarketRegime:
    def test_trending(self):
        dates = pd.date_range("2024-01-01", periods=60, freq="h")
        df = pd.DataFrame({
            "close": np.linspace(1.05, 1.15, 60),
            "high": np.linspace(1.06, 1.16, 60),
            "low": np.linspace(1.04, 1.14, 60),
            "volume": 1000,
        }, index=dates)
        regime = classify_market_regime(df)
        valid = {
            MARKET_REGIME_TRENDING, MARKET_REGIME_HIGH_VOL,
            MARKET_REGIME_RANGING, MARKET_REGIME_LOW_VOL,
        }
        assert regime in valid

    def test_short_dataframe(self):
        df = pd.DataFrame({"close": [1.05] * 5, "high": [1.06] * 5, "low": [1.04] * 5})
        assert classify_market_regime(df) == MARKET_REGIME_RANGING


class TestEdgeBucket:
    def test_none(self):
        assert _edge_bucket(None) == "0-30"

    def test_0_to_30(self):
        assert _edge_bucket(0.2) == "0-30"

    def test_31_to_50(self):
        assert _edge_bucket(0.4) == "31-50"

    def test_51_to_70(self):
        assert _edge_bucket(0.6) == "51-70"

    def test_71_to_85(self):
        assert _edge_bucket(0.8) == "71-85"

    def test_86_to_100(self):
        assert _edge_bucket(0.9) == "86-100"

    def test_boundary_30(self):
        assert _edge_bucket(0.3) == "0-30"

    def test_boundary_50(self):
        assert _edge_bucket(0.5) == "31-50"

    def test_boundary_70(self):
        assert _edge_bucket(0.7) == "51-70"

    def test_boundary_85(self):
        assert _edge_bucket(0.85) == "71-85"


class TestSegmentTrades:
    def test_empty_trades(self):
        result = _segment_trades([], lambda t: t.trading_session, SESSION_KEYS)
        for k in SESSION_KEYS:
            assert result[k] == []

    def test_segments_by_session(self):
        trades = [
            _make_trade(session=TRADING_SESSION_ASIAN),
            _make_trade(session=TRADING_SESSION_LONDON),
            _make_trade(session=TRADING_SESSION_LONDON),
        ]
        result = _segment_trades(trades, lambda t: t.trading_session, SESSION_KEYS)
        assert len(result[TRADING_SESSION_ASIAN]) == 1
        assert len(result[TRADING_SESSION_LONDON]) == 2
        assert len(result[TRADING_SESSION_NEWYORK]) == 0

    def test_unknown_key_dropped(self):
        trades = [
            _make_trade(session="unknown_session"),
        ]
        result = _segment_trades(trades, lambda t: t.trading_session, SESSION_KEYS)
        for k in SESSION_KEYS:
            assert result[k] == []


class TestSegmentMetrics:
    def test_empty_trades(self):
        m = SegmentMetrics.from_trades([])
        assert m.total_trades == 0
        assert m.win_rate == 0.0

    def test_all_wins(self):
        trades = [_make_trade(profit=10) for _ in range(5)]
        m = SegmentMetrics.from_trades(trades)
        assert m.total_trades == 5
        assert m.win_rate == 1.0

    def test_all_losses(self):
        trades = [_make_trade(profit=-10) for _ in range(3)]
        m = SegmentMetrics.from_trades(trades)
        assert m.total_trades == 3
        assert m.win_rate == 0.0
        assert m.net_profit < 0

    def test_mixed_outcomes(self):
        trades = [_make_trade(profit=20) for _ in range(3)]
        trades += [_make_trade(profit=-10) for _ in range(2)]
        m = SegmentMetrics.from_trades(trades)
        assert m.total_trades == 5
        assert m.win_rate == 0.6
        assert m.net_profit == 40.0

    def test_zero_profit_treated_as_loss(self):
        trades = [_make_trade(profit=0)]
        m = SegmentMetrics.from_trades(trades)
        assert m.winning_trades == 0
        assert m.losing_trades == 1

    def test_infinite_profit_factor(self):
        trades = [_make_trade(profit=10)]
        m = SegmentMetrics.from_trades(trades)
        assert m.profit_factor == float("inf")


class TestSegmentComparison:
    def test_ai_better(self):
        ai_trades = [_make_trade(profit=20) for _ in range(5)]
        base_trades = [_make_trade(profit=5) for _ in range(5)]
        sc = SegmentComparison.compare("test", ai_trades, base_trades)
        assert sc.ai_better is True
        assert sc.ai_net_profit_delta > 0

    def test_baseline_better(self):
        ai_trades = [_make_trade(profit=5) for _ in range(3)]
        base_trades = [_make_trade(profit=20) for _ in range(5)]
        sc = SegmentComparison.compare("test", ai_trades, base_trades)
        assert sc.ai_better is False
        assert sc.ai_net_profit_delta < 0

    def test_insufficient_trades(self):
        ai_trades = [_make_trade(profit=10)]
        base_trades = [_make_trade(profit=5)]
        sc = SegmentComparison.compare("test", ai_trades, base_trades)
        assert sc.ai_better is None

    def test_no_trades(self):
        sc = SegmentComparison.compare("test", [], [])
        assert sc.ai.total_trades == 0
        assert sc.baseline.total_trades == 0


class TestAttributionAnalyzer:
    @pytest.fixture
    def analyzer(self):
        return AttributionAnalyzer()

    @pytest.fixture
    def ai_result(self):
        trades = []
        for session in SESSION_KEYS:
            for _ in range(3):
                trades.append(
                    _make_trade(profit=15, session=session,
                                regime=MARKET_REGIME_TRENDING, confidence=0.8)
                )
        for regime in [MARKET_REGIME_RANGING, MARKET_REGIME_HIGH_VOL]:
            for _ in range(2):
                trades.append(
                    _make_trade(profit=10, session=TRADING_SESSION_LONDON,
                                regime=regime, confidence=0.6)
                )
        net = sum(t.profit_loss for t in trades)
        return BacktestResult(total_trades=len(trades), net_profit=net, trades=trades)

    @pytest.fixture
    def baseline_result(self):
        trades = []
        for session in SESSION_KEYS:
            for _ in range(3):
                trades.append(
                    _make_trade(profit=5, session=session,
                                regime=MARKET_REGIME_TRENDING, confidence=0.65)
                )
        for regime in [MARKET_REGIME_RANGING, MARKET_REGIME_HIGH_VOL]:
            for _ in range(2):
                trades.append(
                    _make_trade(profit=8, session=TRADING_SESSION_LONDON,
                                regime=regime, confidence=0.5)
                )
        net = sum(t.profit_loss for t in trades)
        return BacktestResult(total_trades=len(trades), net_profit=net, trades=trades)

    def test_generate_report(self, analyzer, ai_result, baseline_result):
        report = analyzer.generate_report(
            "EURUSD", "1h", ai_result, "sma_crossover", baseline_result
        )
        assert isinstance(report, AttributionReport)
        assert report.symbol == "EURUSD"
        assert report.baseline_name == "sma_crossover"
        assert len(report.by_session) == 3
        assert len(report.by_regime) == 4
        assert len(report.by_edge_bucket) == 5

    def test_report_all_segments_populated(self, analyzer, ai_result, baseline_result):
        report = analyzer.generate_report("EURUSD", "1h", ai_result, "sma", baseline_result)
        for sk in SESSION_KEYS:
            assert sk in report.by_session
        for rk in REGIME_KEYS:
            assert rk in report.by_regime
        for eb in EDGE_BUCKETS:
            assert eb in report.by_edge_bucket

    def test_report_classifications(self, analyzer, ai_result, baseline_result):
        report = analyzer.generate_report("EURUSD", "1h", ai_result, "sma", baseline_result)
        assert isinstance(report.ai_outperforms_in, list)
        assert isinstance(report.ai_underperforms_in, list)
        assert isinstance(report.fallback_dominates_in, list)
        assert isinstance(report.equal_performance_in, list)

    def test_overall_score_computed(self, analyzer, ai_result, baseline_result):
        report = analyzer.generate_report("EURUSD", "1h", ai_result, "sma", baseline_result)
        assert isinstance(report.overall_score, float)

    def test_no_ai_trades(self, analyzer):
        ai_empty = BacktestResult(trades=[])
        baseline = BacktestResult(trades=[_make_trade()])
        report = analyzer.generate_report("EURUSD", "1h", ai_empty, "sma", baseline)
        for sk in SESSION_KEYS:
            assert report.by_session[sk].ai.total_trades == 0

    def test_no_baseline_trades(self, analyzer, ai_result):
        base_empty = BacktestResult(trades=[])
        report = analyzer.generate_report("EURUSD", "1h", ai_result, "sma", base_empty)
        for sk in SESSION_KEYS:
            assert report.by_session[sk].baseline.total_trades == 0

    def test_low_volatility_regime_included(self, analyzer, ai_result, baseline_result):
        report = analyzer.generate_report("EURUSD", "1h", ai_result, "sma", baseline_result)
        assert MARKET_REGIME_LOW_VOL in report.by_regime

    def test_all_edge_buckets_present(self, analyzer, ai_result, baseline_result):
        report = analyzer.generate_report("EURUSD", "1h", ai_result, "sma", baseline_result)
        for eb in EDGE_BUCKETS:
            assert eb in report.by_edge_bucket


class TestToJsonSerializable:
    def test_serialization(self):
        ai_trades = [_make_trade(profit=20) for _ in range(3)]
        base_trades = [_make_trade(profit=5) for _ in range(3)]
        sc = SegmentComparison.compare("test", ai_trades, base_trades)
        report = AttributionReport(
            symbol="EURUSD",
            timeframe="1h",
            baseline_name="sma",
            by_session={"london": sc},
            by_regime={"trending": sc},
            by_edge_bucket={"51-70": sc},
            ai_outperforms_in=["session:london"],
            ai_underperforms_in=[],
            fallback_dominates_in=[],
            equal_performance_in=["regime:ranging"],
        )
        serialized = to_json_serializable(report)
        assert serialized["symbol"] == "EURUSD"
        assert serialized["baseline_name"] == "sma"
        assert "london" in serialized["by_session"]
        assert "trending" in serialized["by_regime"]
        assert "51-70" in serialized["by_edge_bucket"]
        assert "session:london" in serialized["ai_outperforms_in"]
        assert "regime:ranging" in serialized["equal_performance_in"]
        assert serialized["by_session"]["london"]["ai"]["total_trades"] == 3

    def test_infinite_profit_factor_handled(self):
        ai_trades = [_make_trade(profit=20)]
        base_trades = [_make_trade(profit=5)]
        sc = SegmentComparison.compare("test", ai_trades, base_trades)
        report = AttributionReport(symbol="X", timeframe="1h", baseline_name="b")
        report.by_session = {"london": sc}
        serialized = to_json_serializable(report)
        assert serialized["by_session"]["london"]["ai"]["profit_factor"] is None
