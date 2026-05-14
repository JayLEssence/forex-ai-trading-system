from __future__ import annotations

from forex_ai_system.monitoring.execution_quality import ExecutionQualityMonitor
from forex_ai_system.validation.go_no_go import GoNoGoEngine
from forex_ai_system.validation.readiness_scorer import ReadinessInputs, ReadinessScorer


class TestGoNoGoLosingStreaks:
    def test_hold_at_7_consecutive_losses(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=75.0,
            max_drawdown_pct=10.0,
            consecutive_losses=7,
        )
        assert result.decision in ("HOLD", "NO_GO")
        assert any("consecutive" in r.lower() for r in result.reasons)

    def test_no_go_with_7_losses_and_low_score(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=45.0,
            max_drawdown_pct=10.0,
            consecutive_losses=7,
        )
        assert result.decision == "NO_GO"

    def test_ok_with_6_consecutive_losses(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=75.0,
            max_drawdown_pct=5.0,
            consecutive_losses=6,
        )
        assert "consecutive" not in " ".join(result.reasons).lower() or result.decision == "GO"


class TestGoNoGoFailoverHandling:
    def test_go_with_low_failover_rate_rejected(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=85.0,
            max_drawdown_pct=5.0,
            execution_reliability=50.0,
        )
        assert result.decision != "GO"

    def test_hold_with_moderate_failover_rate(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=75.0,
            max_drawdown_pct=10.0,
            execution_reliability=75.0,
        )
        assert result.decision == "HOLD"

    def test_no_go_with_critical_failover_rate(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=55.0,
            max_drawdown_pct=10.0,
            execution_reliability=30.0,
            system_health=40.0,
        )
        assert result.decision == "NO_GO"


class TestReadinessScorerMissingData:
    def test_zero_inputs_still_returns_result(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs()
        result = scorer.compute(inputs)
        assert result["readiness_score"] >= 0
        assert "readiness_score" in result

    def test_partial_inputs(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(
            signal_consistency=0.5,
            max_drawdown_pct=10.0,
        )
        result = scorer.compute(inputs)
        assert 0 <= result["readiness_score"] <= 100

    def test_negative_values_handled(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(
            paper_trading_profitability=-100.0,
            max_drawdown_pct=-5.0,
        )
        result = scorer.compute(inputs)
        assert result["readiness_score"] >= 0


class TestExecutionQualityEdgeCases:
    def test_all_operations_fail(self):
        eq = ExecutionQualityMonitor()
        for _ in range(10):
            eq.record_latency("op", 100.0, success=False)
        assert eq.execution_reliability == 0.0

    def test_mixed_success_failure(self):
        eq = ExecutionQualityMonitor()
        for _ in range(7):
            eq.record_latency("op", 50.0, success=True)
        for _ in range(3):
            eq.record_latency("op", 50.0, success=False)
        assert eq.execution_reliability == 70.0

    def test_zero_slippage(self):
        eq = ExecutionQualityMonitor()
        eq.record_slippage("EURUSD", 1.10000, 1.10000)
        assert eq.avg_slippage_bps == 0.0

    def test_many_slippage_events(self):
        eq = ExecutionQualityMonitor()
        for i in range(600):
            eq.record_slippage("EURUSD", 1.10000, 1.10000 + i * 0.00001)
        assert eq.total_slippage_events == 500  # maxlen

    def test_many_missed_opportunities(self):
        eq = ExecutionQualityMonitor()
        for i in range(300):
            eq.record_missed_opportunity("EURUSD", "slow", float(i))
        metrics = eq.get_metrics()
        assert metrics["issues"]["missed_opportunities"] == 200  # maxlen


class TestReadinessScorerComputeFromSessionEdgeCases:
    def test_zero_trades(self):
        scorer = ReadinessScorer()
        result = scorer.compute_from_session(
            total_trades=0, win_rate=0, total_return_pct=0,
            max_drawdown_pct=0,
        )
        assert 0 <= result["readiness_score"] <= 100

    def test_perfect_conditions(self):
        scorer = ReadinessScorer()
        result = scorer.compute_from_session(
            total_trades=500, win_rate=80.0, total_return_pct=25.0,
            max_drawdown_pct=3.0, failover_rate=100.0, avg_latency_ms=10.0,
        )
        assert result["readiness_score"] >= 70

    def test_terrible_conditions(self):
        scorer = ReadinessScorer()
        result = scorer.compute_from_session(
            total_trades=500, win_rate=20.0, total_return_pct=-30.0,
            max_drawdown_pct=40.0, failover_rate=20.0, avg_latency_ms=1000.0,
            attribution=0.1, strategy_stability=0.1,
        )
        assert result["readiness_score"] <= 30
