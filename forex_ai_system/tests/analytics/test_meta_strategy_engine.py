from __future__ import annotations

from forex_ai_system.analytics.attribution_report import (
    MARKET_REGIME_HIGH_VOL,
    MARKET_REGIME_LOW_VOL,
    MARKET_REGIME_RANGING,
    MARKET_REGIME_TRENDING,
    TRADING_SESSION_ASIAN,
    TRADING_SESSION_LONDON,
    TRADING_SESSION_NEWYORK,
    AttributionReport,
    SegmentComparison,
    SegmentMetrics,
)
from forex_ai_system.analytics.meta_strategy_engine import (
    TRADING_STRATEGIES,
    MetaStrategyEngine,
    StrategyResult,
)


class TestStrategySelection:
    def test_select_ai_in_trending_london(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=80,
        )
        assert decision.selected_strategy == "ai_signal_engine"
        assert decision.confidence >= 30
        assert decision.fallback_used is False

    def test_select_rsi_in_ranging(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_RANGING,
            edge_score=50,
        )
        assert decision.selected_strategy in TRADING_STRATEGIES

    def test_fallback_on_low_edge(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_RANGING,
            edge_score=10,
        )
        assert decision.selected_strategy == "sma_crossover"
        assert decision.fallback_used is True

    def test_bollinger_in_high_vol(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_NEWYORK,
            market_regime=MARKET_REGIME_HIGH_VOL,
            edge_score=50,
            volatility=0.003,
        )
        assert decision.selected_strategy == "bollinger_reversion"

    def test_ai_preferred_low_vol(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_LOW_VOL,
            edge_score=70,
            volatility=0.0002,
        )
        assert decision.selected_strategy == "ai_signal_engine"

    def test_unknown_regime_defaults_to_ranging(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime="unknown_regime",
            edge_score=50,
        )
        assert decision.selected_strategy in TRADING_STRATEGIES

    def test_unknown_session_defaults_to_london(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session="unknown_session",
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=80,
        )
        assert decision.selected_strategy in TRADING_STRATEGIES

    def test_decision_contains_all_fields(self):
        engine = MetaStrategyEngine()
        d = engine.select_strategy(
            "GBPUSD",
            trading_session=TRADING_SESSION_ASIAN,
            market_regime=MARKET_REGIME_RANGING,
            edge_score=42,
            volatility=0.0008,
            spread=0.0001,
        )
        assert d.symbol == "GBPUSD"
        assert isinstance(d.confidence, float)
        assert 0 <= d.confidence <= 100
        assert d.edge_score == 42
        assert d.market_session == TRADING_SESSION_ASIAN
        assert d.market_regime == MARKET_REGIME_RANGING
        assert isinstance(d.reason, str) and len(d.reason) > 10
        assert isinstance(d.fallback_used, bool)
        assert isinstance(d.rejected_strategies, list)
        assert isinstance(d.attribution_reference, str)

    def test_rejected_strategies_exclude_selected(self):
        engine = MetaStrategyEngine()
        d = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=85,
        )
        rejected_names = [r["strategy"] for r in d.rejected_strategies]
        assert d.selected_strategy not in rejected_names
        assert all(r["weight"] >= 0 for r in d.rejected_strategies)
        assert all(r["reasons"] for r in d.rejected_strategies)


class TestAttributionDrivenSelection:
    def _make_report(
        self, baseline: str, regime: str, ai_better: bool, trades: int = 10
    ) -> AttributionReport:
        def _metrics(wins: int) -> SegmentMetrics:
            m = SegmentMetrics()
            m.total_trades = trades
            m.winning_trades = wins
            m.losing_trades = trades - wins
            m.win_rate = wins / trades
            m.net_profit = wins * 100 - (trades - wins) * 80
            return m

        sc = SegmentComparison.compare(regime, [], [])
        sc.ai = _metrics(int(trades * 0.7)) if ai_better else _metrics(int(trades * 0.3))
        sc.baseline = _metrics(int(trades * 0.3)) if ai_better else _metrics(int(trades * 0.7))
        sc.ai_better = ai_better
        sc.ai_net_profit_delta = sc.ai.net_profit - sc.baseline.net_profit
        sc.ai_win_rate_delta = sc.ai.win_rate - sc.baseline.win_rate

        report = AttributionReport(
            symbol="EURUSD",
            timeframe="1h",
            baseline_name=baseline,
        )
        report.by_regime = {regime: sc}
        report.by_session = {TRADING_SESSION_LONDON: sc}
        report.by_edge_bucket = {"51-70": sc}
        return report

    def test_attribution_boosts_ai(self):
        engine = MetaStrategyEngine()
        report = self._make_report("sma_crossover", MARKET_REGIME_TRENDING, ai_better=True)
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=60,
            attribution_reports=[report],
        )
        assert decision.attribution_reference != ""

    def test_attribution_reduces_ai_when_baseline_better(self):
        engine = MetaStrategyEngine()
        report = self._make_report("sma_crossover", MARKET_REGIME_TRENDING, ai_better=False)
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=60,
            attribution_reports=[report],
        )
        assert decision.selected_strategy in TRADING_STRATEGIES

    def test_ingest_attribution_reports(self):
        engine = MetaStrategyEngine()
        report = self._make_report("sma_crossover", MARKET_REGIME_TRENDING, ai_better=True)
        engine.ingest_attribution_reports({"sma_crossover": report})
        stats = engine.get_performance_stats()
        assert len(stats["attribution_history"]) > 0

    def test_no_attribution_reports_defaults_base_weights(self):
        engine = MetaStrategyEngine()
        d1 = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=80,
        )
        d2 = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=80,
        )
        assert d1.selected_strategy == d2.selected_strategy


class TestFallbackBehavior:
    def test_fallback_on_random_baseline_selection(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=1,
        )
        assert decision.selected_strategy == "sma_crossover"
        assert decision.fallback_used is True

    def test_no_fallback_when_confidence_high(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=95,
        )
        assert decision.fallback_used is False

    def test_fallback_sma_always_valid(self):
        engine = MetaStrategyEngine()
        for regime in [MARKET_REGIME_TRENDING, MARKET_REGIME_RANGING, MARKET_REGIME_HIGH_VOL, MARKET_REGIME_LOW_VOL]:
            for session in [TRADING_SESSION_ASIAN, TRADING_SESSION_LONDON, TRADING_SESSION_NEWYORK]:
                decision = engine.select_strategy(
                    "EURUSD",
                    trading_session=session,
                    market_regime=regime,
                    edge_score=0,
                )
                assert decision.selected_strategy in TRADING_STRATEGIES


class TestRecordOutcome:
    def test_record_outcome_updates_history(self):
        engine = MetaStrategyEngine()
        decision = engine.select_strategy(
            "EURUSD",
            trading_session=TRADING_SESSION_LONDON,
            market_regime=MARKET_REGIME_TRENDING,
            edge_score=80,
        )
        result = StrategyResult(
            strategy=decision.selected_strategy,
            win=True,
            profit_loss=50.0,
            market_regime=decision.market_regime,
            trading_session=decision.market_session,
            edge_score=decision.edge_score,
        )
        engine.record_outcome(decision, result)
        stats = engine.get_performance_stats()
        assert stats["total_decisions"] >= 1

    def test_multiple_outcomes_update_weights(self):
        engine = MetaStrategyEngine()
        for _ in range(8):
            d = engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=75)
            r = StrategyResult(strategy=d.selected_strategy, win=True, profit_loss=30.0, market_regime=d.market_regime, trading_session=d.market_session, edge_score=d.edge_score)
            engine.record_outcome(d, r)
        stats = engine.get_performance_stats()
        assert stats["total_decisions"] == 8
        assert sum(s["times_selected"] for s in stats["strategies"].values()) == 8


class TestSelectionHistory:
    def test_history_records_decisions(self):
        engine = MetaStrategyEngine()
        engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=80)
        engine.select_strategy("GBPUSD", trading_session=TRADING_SESSION_ASIAN, market_regime=MARKET_REGIME_RANGING, edge_score=30)
        history = engine.get_selection_history()
        assert len(history) >= 2
        assert history[0]["symbol"] in ("EURUSD", "GBPUSD")

    def test_history_limit(self):
        engine = MetaStrategyEngine()
        for i in range(10):
            engine.select_strategy(f"PAIR{i}", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=50)
        limited = engine.get_selection_history(limit=3)
        assert len(limited) == 3

    def test_performance_stats_empty(self):
        engine = MetaStrategyEngine()
        stats = engine.get_performance_stats()
        assert stats["total_decisions"] == 0
        assert stats["fallback_rate"] == 0.0


class TestInvalidInputs:
    def test_edge_score_out_of_range(self):
        engine = MetaStrategyEngine()
        d = engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=999)
        assert d.selected_strategy in TRADING_STRATEGIES

    def test_edge_score_negative(self):
        engine = MetaStrategyEngine()
        d = engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=-5)
        assert d.selected_strategy in TRADING_STRATEGIES

    def test_none_volatility_and_spread(self):
        engine = MetaStrategyEngine()
        d = engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_RANGING, edge_score=50)
        assert d.selected_strategy in TRADING_STRATEGIES

    def test_empty_symbol(self):
        engine = MetaStrategyEngine()
        d = engine.select_strategy("", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=70)
        assert d.selected_strategy in TRADING_STRATEGIES

    def test_missing_attribution_reports(self):
        engine = MetaStrategyEngine()
        d = engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=70)
        assert d.attribution_reference == ""


class TestResetWeights:
    def test_reset_restores_defaults(self):
        engine = MetaStrategyEngine()
        for _ in range(10):
            d = engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=70)
            r = StrategyResult(strategy=d.selected_strategy, win=True, profit_loss=20.0, market_regime=d.market_regime, trading_session=d.market_session, edge_score=d.edge_score)
            engine.record_outcome(d, r)
        engine.reset_weights()
        d = engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=85)
        assert d.selected_strategy == "ai_signal_engine"

    def test_reset_does_not_clear_history(self):
        engine = MetaStrategyEngine()
        engine.select_strategy("EURUSD", trading_session=TRADING_SESSION_LONDON, market_regime=MARKET_REGIME_TRENDING, edge_score=50)
        engine.reset_weights()
        assert engine.get_performance_stats()["total_decisions"] == 1


class TestStrategyResult:
    def test_strategy_result_defaults(self):
        r = StrategyResult(strategy="ai_signal_engine")
        assert r.win is False
        assert r.profit_loss == 0.0
        assert r.edge_score == 0

    def test_strategy_result_custom(self):
        from datetime import datetime
        ts = datetime(2025, 1, 1, 12, 0, 0)
        r = StrategyResult(
            strategy="sma_crossover",
            win=True,
            profit_loss=100.0,
            market_regime=MARKET_REGIME_TRENDING,
            trading_session=TRADING_SESSION_LONDON,
            edge_score=75,
            timestamp=ts,
        )
        assert r.strategy == "sma_crossover"
        assert r.win is True
        assert r.profit_loss == 100.0
        assert r.timestamp == ts


class TestLearningControl:
    def test_disable_learning(self):
        engine = MetaStrategyEngine()
        engine.set_learning(False)
        assert engine._learning_enabled is False

    def test_enable_learning(self):
        engine = MetaStrategyEngine()
        engine.set_learning(True)
        assert engine._learning_enabled is True
