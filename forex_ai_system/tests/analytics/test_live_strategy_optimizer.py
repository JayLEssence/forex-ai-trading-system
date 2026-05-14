from __future__ import annotations

from forex_ai_system.analytics.attribution_report import (
    MARKET_REGIME_HIGH_VOL,
    MARKET_REGIME_RANGING,
    MARKET_REGIME_TRENDING,
    TRADING_SESSION_ASIAN,
    TRADING_SESSION_LONDON,
    TRADING_SESSION_NEWYORK,
    AttributionReport,
    SegmentComparison,
    SegmentMetrics,
)
from forex_ai_system.analytics.live_strategy_optimizer import (
    MAX_WEIGHT,
    MIN_WEIGHT,
    OPTIMIZER_REGIMES,
    OPTIMIZER_SESSIONS,
    OPTIMIZER_STRATEGIES,
    LiveStrategyOptimizer,
    StrategyWeightsUpdate,
    TradeOutcome,
)


class TestInitialWeights:
    def test_global_weights_start_correct(self):
        opt = LiveStrategyOptimizer()
        w = opt.get_weights()
        assert w["global"]["ai_signal_engine"] == 0.40
        assert w["global"]["sma_crossover"] == 0.20
        assert w["global"]["rsi_only"] == 0.20
        assert w["global"]["bollinger_reversion"] == 0.20

    def test_regime_weights_initialized(self):
        opt = LiveStrategyOptimizer()
        w = opt.get_weights()
        for r in OPTIMIZER_REGIMES:
            assert r in w["regime"]
            for s in OPTIMIZER_STRATEGIES:
                assert w["regime"][r][s] >= 0

    def test_session_weights_initialized(self):
        opt = LiveStrategyOptimizer()
        w = opt.get_weights()
        for s in OPTIMIZER_SESSIONS:
            assert s in w["session"]


class TestWeightNormalization:
    def test_weights_sum_to_one(self):
        opt = LiveStrategyOptimizer()
        w = opt.get_weights()
        assert abs(sum(w["global"].values()) - 1.0) < 0.01
        for r in OPTIMIZER_REGIMES:
            assert abs(sum(w["regime"][r].values()) - 1.0) < 0.01
        for s in OPTIMIZER_SESSIONS:
            assert abs(sum(w["session"][s].values()) - 1.0) < 0.01

    def test_weights_stay_in_bounds_after_updates(self):
        opt = LiveStrategyOptimizer()
        for i in range(50):
            outcome = TradeOutcome(
                strategy=OPTIMIZER_STRATEGIES[i % 4],
                symbol="EURUSD",
                win=i % 2 == 0,
                profit_loss=10.0 if i % 2 == 0 else -5.0,
                market_regime=OPTIMIZER_REGIMES[i % 4],
                trading_session=OPTIMIZER_SESSIONS[i % 3],
                edge_score=50,
            )
            opt.record_outcome(outcome)
        opt.update_weights()
        w = opt.get_weights()
        for s in OPTIMIZER_STRATEGIES:
            assert MIN_WEIGHT <= w["global"][s] <= MAX_WEIGHT
        for r in OPTIMIZER_REGIMES:
            for s in OPTIMIZER_STRATEGIES:
                assert MIN_WEIGHT <= w["regime"][r][s] <= MAX_WEIGHT
        for sess in OPTIMIZER_SESSIONS:
            for s in OPTIMIZER_STRATEGIES:
                assert MIN_WEIGHT <= w["session"][sess][s] <= MAX_WEIGHT


class TestRegimeSpecificWeights:
    def test_regime_weights_isolated(self):
        opt = LiveStrategyOptimizer()
        for i in range(30):
            outcome = TradeOutcome(
                strategy="ai_signal_engine",
                symbol="EURUSD",
                win=True,
                profit_loss=50.0,
                market_regime=MARKET_REGIME_TRENDING,
                trading_session=TRADING_SESSION_LONDON,
                edge_score=80,
            )
            opt.record_outcome(outcome)
        opt.update_weights()
        w = opt.get_weights()
        trending_ai = w["regime"][MARKET_REGIME_TRENDING]["ai_signal_engine"]
        ranging_ai = w["regime"][MARKET_REGIME_RANGING]["ai_signal_engine"]
        assert trending_ai != ranging_ai or trending_ai == MAX_WEIGHT


class TestSmoothingStability:
    def test_single_trade_minimal_impact(self):
        opt = LiveStrategyOptimizer()
        old_w = dict(opt.get_weights()["global"])
        outcome = TradeOutcome(
            strategy="ai_signal_engine",
            symbol="EURUSD",
            win=False,
            profit_loss=-100.0,
            market_regime=MARKET_REGIME_TRENDING,
            trading_session=TRADING_SESSION_LONDON,
            edge_score=30,
        )
        opt.record_outcome(outcome)
        opt.update_weights()
        new_w = opt.get_weights()["global"]
        for s in OPTIMIZER_STRATEGIES:
            assert abs(new_w[s] - old_w[s]) < 0.15

    def test_large_batch_drifts_weights(self):
        opt = LiveStrategyOptimizer()
        for i in range(100):
            win = i % 5 != 0
            outcome = TradeOutcome(
                strategy="ai_signal_engine" if win else "sma_crossover",
                symbol="EURUSD",
                win=win,
                profit_loss=20.0 if win else -10.0,
                market_regime=MARKET_REGIME_TRENDING,
                trading_session=TRADING_SESSION_LONDON,
                edge_score=70,
            )
            opt.record_outcome(outcome)
        opt.update_weights()
        w = opt.get_weights()["global"]
        assert w["ai_signal_engine"] > w["sma_crossover"]


class TestNoDrift:
    def test_no_drift_on_random_data(self):
        opt = LiveStrategyOptimizer()
        import random
        rng = random.Random(42)
        for i in range(200):
            outcome = TradeOutcome(
                strategy=OPTIMIZER_STRATEGIES[rng.randint(0, 3)],
                symbol="EURUSD",
                win=rng.random() > 0.5,
                profit_loss=rng.uniform(-20, 20),
                market_regime=OPTIMIZER_REGIMES[rng.randint(0, 3)],
                trading_session=OPTIMIZER_SESSIONS[rng.randint(0, 2)],
                edge_score=rng.randint(0, 100),
            )
            opt.record_outcome(outcome)
        opt.update_weights()
        w = opt.get_weights()["global"]
        total = sum(w.values())
        assert abs(total - 1.0) < 0.01
        # no single strategy should dominate with random data
        max_weight = max(w.values())
        assert max_weight < MAX_WEIGHT + 0.01


class TestWeightBounds:
    def test_min_weight_enforced(self):
        opt = LiveStrategyOptimizer()
        for i in range(100):
            outcome = TradeOutcome(
                strategy="sma_crossover",
                symbol="EURUSD",
                win=False,
                profit_loss=-50.0,
                market_regime=MARKET_REGIME_RANGING,
                trading_session=TRADING_SESSION_ASIAN,
                edge_score=10,
            )
            opt.record_outcome(outcome)
        opt.update_weights()
        w = opt.get_weights()["global"]
        for s in OPTIMIZER_STRATEGIES:
            assert w[s] >= MIN_WEIGHT

    def test_max_weight_enforced(self):
        opt = LiveStrategyOptimizer()
        for i in range(200):
            outcome = TradeOutcome(
                strategy="ai_signal_engine",
                symbol="EURUSD",
                win=True,
                profit_loss=100.0,
                market_regime=MARKET_REGIME_TRENDING,
                trading_session=TRADING_SESSION_LONDON,
                edge_score=95,
            )
            opt.record_outcome(outcome)
        opt.update_weights()
        w = opt.get_weights()["global"]
        for s in OPTIMIZER_STRATEGIES:
            assert w[s] <= MAX_WEIGHT


class TestPerformanceDrivenAdaptation:
    def test_winning_strategy_weight_increases(self):
        opt = LiveStrategyOptimizer()
        for i in range(60):
            outcome = TradeOutcome(
                strategy="ai_signal_engine",
                symbol="EURUSD",
                win=True,
                profit_loss=30.0,
                market_regime=MARKET_REGIME_TRENDING,
                trading_session=TRADING_SESSION_LONDON,
                edge_score=75,
            )
            opt.record_outcome(outcome)
        old_ai = opt.get_weights()["global"]["ai_signal_engine"]
        opt.update_weights()
        new_ai = opt.get_weights()["global"]["ai_signal_engine"]
        assert new_ai >= old_ai

    def test_losing_strategy_weight_decreases(self):
        opt = LiveStrategyOptimizer()
        for i in range(60):
            outcome = TradeOutcome(
                strategy="rsi_only",
                symbol="EURUSD",
                win=False,
                profit_loss=-30.0,
                market_regime=MARKET_REGIME_RANGING,
                trading_session=TRADING_SESSION_LONDON,
                edge_score=30,
            )
            opt.record_outcome(outcome)
        old_rsi = opt.get_weights()["global"]["rsi_only"]
        opt.update_weights()
        new_rsi = opt.get_weights()["global"]["rsi_only"]
        assert new_rsi <= old_rsi


class TestTradeOutcome:
    def test_from_meta_result(self):
        outcome = TradeOutcome.from_meta_result(
            strategy="ai_signal_engine",
            symbol="EURUSD",
            win=True,
            profit_loss=50.0,
            regime=MARKET_REGIME_TRENDING,
            session=TRADING_SESSION_LONDON,
            edge=80,
        )
        assert outcome.strategy == "ai_signal_engine"
        assert outcome.win is True
        assert outcome.profit_loss == 50.0

    def test_default_timestamp(self):
        outcome = TradeOutcome(strategy="sma_crossover", symbol="EURUSD", win=True, profit_loss=10.0, market_regime="trending", trading_session="london", edge_score=50)
        assert outcome.timestamp is not None


class TestStrategyWeightsUpdate:
    def test_update_returns_valid_structure(self):
        opt = LiveStrategyOptimizer()
        outcome = TradeOutcome(strategy="ai_signal_engine", symbol="EURUSD", win=True, profit_loss=100.0, market_regime=MARKET_REGIME_TRENDING, trading_session=TRADING_SESSION_LONDON, edge_score=90)
        opt.record_outcome(outcome)
        update = opt.update_weights(symbol="EURUSD")
        assert isinstance(update, StrategyWeightsUpdate)
        assert update.symbol == "EURUSD"
        assert len(update.global_weights) == 4
        assert len(update.regime_weights) >= 1
        assert len(update.session_weights) >= 1
        assert isinstance(update.reason, str)

    def test_batch_update(self):
        opt = LiveStrategyOptimizer()
        outcomes = [
            TradeOutcome(strategy="ai_signal_engine", symbol="EURUSD", win=True, profit_loss=10.0, market_regime=MARKET_REGIME_TRENDING, trading_session=TRADING_SESSION_LONDON, edge_score=60),
            TradeOutcome(strategy="sma_crossover", symbol="EURUSD", win=False, profit_loss=-5.0, market_regime=MARKET_REGIME_RANGING, trading_session=TRADING_SESSION_ASIAN, edge_score=40),
        ]
        opt.record_outcomes_batch(outcomes)
        update = opt.update_weights()
        assert update.recent_performance_summary["total_outcomes"] == 2


class TestResetWeights:
    def test_reset_restores_defaults(self):
        opt = LiveStrategyOptimizer()
        for i in range(30):
            outcome = TradeOutcome(strategy="bollinger_reversion", symbol="EURUSD", win=True, profit_loss=20.0, market_regime=MARKET_REGIME_HIGH_VOL, trading_session=TRADING_SESSION_NEWYORK, edge_score=70)
            opt.record_outcome(outcome)
        opt.update_weights()
        opt.reset_weights()
        w = opt.get_weights()
        assert w["global"]["ai_signal_engine"] == 0.40
        assert w["global"]["sma_crossover"] == 0.20
        assert w["global"]["rsi_only"] == 0.20
        assert w["global"]["bollinger_reversion"] == 0.20

    def test_reset_clears_performance(self):
        opt = LiveStrategyOptimizer()
        outcome = TradeOutcome(strategy="ai_signal_engine", symbol="EURUSD", win=True, profit_loss=10.0, market_regime=MARKET_REGIME_TRENDING, trading_session=TRADING_SESSION_LONDON, edge_score=50)
        opt.record_outcome(outcome)
        opt.update_weights()
        opt.reset_weights()
        perf = opt.get_performance()
        assert perf["total_outcomes"] == 0


class TestGetWeightHistory:
    def test_history_records_updates(self):
        opt = LiveStrategyOptimizer()
        assert len(opt.get_weight_history()) == 0
        outcome = TradeOutcome(strategy="ai_signal_engine", symbol="EURUSD", win=True, profit_loss=10.0, market_regime=MARKET_REGIME_TRENDING, trading_session=TRADING_SESSION_LONDON, edge_score=50)
        opt.record_outcome(outcome)
        opt.update_weights()
        assert len(opt.get_weight_history()) == 1

    def test_history_limit(self):
        opt = LiveStrategyOptimizer()
        for i in range(10):
            outcome = TradeOutcome(strategy="ai_signal_engine", symbol="EURUSD", win=i % 2 == 0, profit_loss=10.0, market_regime=MARKET_REGIME_TRENDING, trading_session=TRADING_SESSION_LONDON, edge_score=50)
            opt.record_outcome(outcome)
            opt.update_weights()
        assert len(opt.get_weight_history(limit=3)) == 3
        assert len(opt.get_weight_history(limit=100)) == 10


class TestAttributionIngest:
    def _make_report(self, regime: str, ai_better: bool, trades: int = 10) -> AttributionReport:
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
        report = AttributionReport(symbol="EURUSD", timeframe="1h", baseline_name="sma_crossover")
        report.by_regime = {regime: sc}
        report.by_session = {TRADING_SESSION_LONDON: sc}
        report.by_edge_bucket = {"51-70": sc}
        return report

    def test_ingest_populates_performance(self):
        opt = LiveStrategyOptimizer()
        report = self._make_report(MARKET_REGIME_TRENDING, ai_better=True)
        opt.ingest_attribution_report(report)
        opt.update_weights()
        assert opt.get_performance()["total_outcomes"] == 0  # ingest sets trades but no outcomes
        w = opt.get_weights()
        assert "regime" in w
        assert MARKET_REGIME_TRENDING in w["regime"]


class TestEdgeCases:
    def test_no_outcomes_stable(self):
        opt = LiveStrategyOptimizer()
        update = opt.update_weights()
        assert abs(sum(update.global_weights.values()) - 1.0) < 0.01

    def test_single_outcome_does_not_crash(self):
        opt = LiveStrategyOptimizer()
        outcome = TradeOutcome(strategy="ai_signal_engine", symbol="EURUSD", win=True, profit_loss=10.0, market_regime=MARKET_REGIME_TRENDING, trading_session=TRADING_SESSION_LONDON, edge_score=50)
        opt.record_outcome(outcome)
        update = opt.update_weights()
        assert update.global_weights["ai_signal_engine"] >= 0.05

    def test_negative_profit_loss_handled(self):
        opt = LiveStrategyOptimizer()
        outcome = TradeOutcome(strategy="sma_crossover", symbol="EURUSD", win=False, profit_loss=-500.0, market_regime=MARKET_REGIME_RANGING, trading_session=TRADING_SESSION_ASIAN, edge_score=10)
        opt.record_outcome(outcome)
        opt.update_weights()
        w = opt.get_weights()["global"]
        assert abs(sum(w.values()) - 1.0) < 0.01

    def test_all_strategies_have_weights(self):
        opt = LiveStrategyOptimizer()
        w = opt.get_weights()["global"]
        for s in OPTIMIZER_STRATEGIES:
            assert s in w
