from __future__ import annotations

from forex_ai_system.validation.readiness_scorer import (
    ReadinessInputs,
    ReadinessScorer,
    ReadinessThreshold,
    classify_readiness,
    get_readiness_scorer,
)


class TestClassifyReadiness:
    def test_not_ready(self):
        assert classify_readiness(0) == ReadinessThreshold.NOT_READY
        assert classify_readiness(25) == ReadinessThreshold.NOT_READY
        assert classify_readiness(49) == ReadinessThreshold.NOT_READY

    def test_unstable(self):
        assert classify_readiness(50) == ReadinessThreshold.UNSTABLE
        assert classify_readiness(60) == ReadinessThreshold.UNSTABLE
        assert classify_readiness(69) == ReadinessThreshold.UNSTABLE

    def test_paper_ready(self):
        assert classify_readiness(70) == ReadinessThreshold.PAPER_READY
        assert classify_readiness(75) == ReadinessThreshold.PAPER_READY
        assert classify_readiness(84) == ReadinessThreshold.PAPER_READY

    def test_strong_candidate(self):
        assert classify_readiness(85) == ReadinessThreshold.STRONG_CANDIDATE
        assert classify_readiness(90) == ReadinessThreshold.STRONG_CANDIDATE
        assert classify_readiness(94) == ReadinessThreshold.STRONG_CANDIDATE

    def test_advanced(self):
        assert classify_readiness(95) == ReadinessThreshold.ADVANCED
        assert classify_readiness(100) == ReadinessThreshold.ADVANCED

    def test_out_of_range_low(self):
        assert classify_readiness(-1) == ReadinessThreshold.NOT_READY

    def test_out_of_range_high(self):
        assert classify_readiness(101) == ReadinessThreshold.NOT_READY


class TestReadinessScorerSingleton:
    def test_singleton(self):
        s1 = get_readiness_scorer()
        s2 = get_readiness_scorer()
        assert s1 is s2

    def test_default_ruin_model_initialized(self):
        scorer = ReadinessScorer()
        assert scorer._ruin_model is not None


class TestReadinessScorerCompute:
    def test_perfect_inputs_scores_100(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(
            signal_consistency=0.9,
            paper_trading_profitability=15.0,
            max_drawdown_pct=3.0,
            failover_success_rate=100.0,
            risk_of_ruin_pct=2.0,
            execution_avg_latency_ms=50.0,
            attribution_consistency=0.9,
            strategy_selection_stability=0.9,
        )
        result = scorer.compute(inputs)
        assert result["readiness_score"] >= 95.0
        assert result["threshold"] == "advanced"
        assert len(result["penalties"]) == 0

    def test_poor_signal_consistency_deducts(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(signal_consistency=0.3)
        result = scorer.compute(inputs)
        assert result["readiness_score"] <= 85
        assert "signal_consistency_below_40pct" in result["penalties"]

    def test_moderate_signal_consistency_deducts_less(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(signal_consistency=0.5)
        result = scorer.compute(inputs)
        assert "signal_consistency_below_60pct" in result["penalties"]

    def test_negative_profitability_deducts(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(paper_trading_profitability=-8.0)
        result = scorer.compute(inputs)
        assert "profitability_below_minus_5pct" in result["penalties"]

    def test_severe_loss_deducts_heavily(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(paper_trading_profitability=-15.0)
        result = scorer.compute(inputs)
        assert "profitability_below_minus_10pct" in result["penalties"]

    def test_high_drawdown_deducts(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(max_drawdown_pct=20.0)
        result = scorer.compute(inputs)
        assert "max_drawdown_exceeds_15pct" in result["penalties"]

    def test_critical_drawdown_deducts_heavily(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(max_drawdown_pct=30.0)
        result = scorer.compute(inputs)
        assert "max_drawdown_exceeds_25pct" in result["penalties"]

    def test_low_failover_rate_deducts(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(failover_success_rate=60.0)
        result = scorer.compute(inputs)
        assert "failover_rate_below_80pct" in result["penalties"]

    def test_high_risk_of_ruin_deducts(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(risk_of_ruin_pct=20.0)
        result = scorer.compute(inputs)
        assert "risk_of_ruin_above_15pct" in result["penalties"]

    def test_critical_risk_of_ruin_deducts_heavily(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(risk_of_ruin_pct=35.0)
        result = scorer.compute(inputs)
        assert "risk_of_ruin_above_30pct" in result["penalties"]

    def test_high_latency_deducts(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(execution_avg_latency_ms=300.0)
        result = scorer.compute(inputs)
        assert "avg_latency_above_200ms" in result["penalties"]

    def test_critical_latency_deducts_heavily(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(execution_avg_latency_ms=600.0)
        result = scorer.compute(inputs)
        assert "avg_latency_above_500ms" in result["penalties"]

    def test_low_attribution_consistency_deducts(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(attribution_consistency=0.4)
        result = scorer.compute(inputs)
        assert "attribution_consistency_below_50pct" in result["penalties"]

    def test_low_strategy_stability_deducts(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(strategy_selection_stability=0.3)
        result = scorer.compute(inputs)
        assert "strategy_stability_below_50pct" in result["penalties"]

    def test_score_clamped_to_zero(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(
            signal_consistency=0.0,
            paper_trading_profitability=-50.0,
            max_drawdown_pct=50.0,
            failover_success_rate=0.0,
            risk_of_ruin_pct=100.0,
            execution_avg_latency_ms=10000.0,
            attribution_consistency=0.0,
            strategy_selection_stability=0.0,
        )
        result = scorer.compute(inputs)
        assert result["readiness_score"] == 0.0
        assert result["threshold"] == "not_ready"

    def test_score_capped_at_100(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(
            signal_consistency=1.0,
            paper_trading_profitability=100.0,
            max_drawdown_pct=0.0,
            failover_success_rate=100.0,
            risk_of_ruin_pct=0.0,
            execution_avg_latency_ms=0.0,
            attribution_consistency=1.0,
            strategy_selection_stability=1.0,
        )
        result = scorer.compute(inputs)
        assert result["readiness_score"] == 100.0

    def test_result_contains_expected_keys(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs()
        result = scorer.compute(inputs)
        assert "readiness_score" in result
        assert "threshold" in result
        assert "threshold_label" in result
        assert "penalties" in result
        assert "breakdown" in result
        assert len(result["breakdown"]) == 8

    def test_multiple_penalties_accumulate(self):
        scorer = ReadinessScorer()
        inputs = ReadinessInputs(
            signal_consistency=0.3,
            paper_trading_profitability=-12.0,
            max_drawdown_pct=28.0,
        )
        result = scorer.compute(inputs)
        assert len(result["penalties"]) >= 3


class TestReadinessScorerComputeFromSession:
    def test_compute_from_session_returns_valid_result(self):
        scorer = ReadinessScorer()
        result = scorer.compute_from_session(
            total_trades=100,
            win_rate=60.0,
            total_return_pct=5.0,
            max_drawdown_pct=8.0,
        )
        assert "readiness_score" in result
        assert 0 <= result["readiness_score"] <= 100
