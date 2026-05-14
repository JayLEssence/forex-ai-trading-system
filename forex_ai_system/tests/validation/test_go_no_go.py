from __future__ import annotations

from forex_ai_system.validation.go_no_go import (
    GoNoGoDecision,
    GoNoGoEngine,
    GoNoGoResult,
    get_go_no_go,
)
from forex_ai_system.validation.readiness_scorer import ReadinessInputs


class TestGoNoGoDecision:
    def test_enum_values(self):
        assert GoNoGoDecision.GO.value == "GO"
        assert GoNoGoDecision.HOLD.value == "HOLD"
        assert GoNoGoDecision.NO_GO.value == "NO_GO"


class TestGoNoGoResult:
    def test_to_dict(self):
        result = GoNoGoResult(
            decision=GoNoGoDecision.GO,
            readiness_score=90.0,
            reasons=["Score high", "Drawdown low"],
            details={"key": "value"},
        )
        d = result.to_dict()
        assert d["decision"] == "GO"
        assert d["readiness_score"] == 90.0
        assert d["reasons"] == ["Score high", "Drawdown low"]


class TestGoNoGoEngineSingleton:
    def test_singleton(self):
        g1 = get_go_no_go()
        g2 = get_go_no_go()
        assert g1 is g2

    def test_default_scorer_initialized(self):
        engine = GoNoGoEngine()
        assert engine._scorer is not None


class TestGoNoGoEngine:
    def test_go_decision_with_excellent_conditions(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=90.0,
            max_drawdown_pct=5.0,
            execution_reliability=98.0,
        )
        assert result.decision == GoNoGoDecision.GO
        assert result.reasons[0] == "Readiness score >= 85"

    def test_go_edge_case_boundary(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=85.0,
            max_drawdown_pct=14.99,
            execution_reliability=95.0,
        )
        assert result.decision == GoNoGoDecision.GO

    def test_go_fails_if_drawdown_above_15(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=90.0,
            max_drawdown_pct=16.0,
            execution_reliability=98.0,
        )
        assert result.decision != GoNoGoDecision.GO

    def test_go_fails_if_reliability_below_95(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=90.0,
            max_drawdown_pct=5.0,
            execution_reliability=93.0,
        )
        assert result.decision != GoNoGoDecision.GO

    def test_no_go_with_low_score(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=40.0,
            max_drawdown_pct=10.0,
        )
        assert result.decision == GoNoGoDecision.NO_GO

    def test_no_go_with_high_ruin_and_high_drawdown(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=55.0,
            max_drawdown_pct=30.0,
            risk_of_ruin_pct=40.0,
        )
        assert result.decision == GoNoGoDecision.NO_GO

    def test_no_go_with_low_score_and_high_ruin(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=55.0,
            max_drawdown_pct=10.0,
            risk_of_ruin_pct=35.0,
        )
        assert result.decision == GoNoGoDecision.NO_GO

    def test_hold_with_moderate_issues(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=75.0,
            max_drawdown_pct=22.0,
            execution_reliability=85.0,
            system_health=70.0,
        )
        assert result.decision == GoNoGoDecision.HOLD

    def test_hold_with_consecutive_losses(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=75.0,
            max_drawdown_pct=10.0,
            consecutive_losses=7,
        )
        assert result.decision == GoNoGoDecision.HOLD

    def test_hold_fallback_when_no_strong_signal(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=70.0,
            max_drawdown_pct=10.0,
        )
        assert result.decision == GoNoGoDecision.HOLD

    def test_hold_when_drawdown_exceeds_20(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=75.0,
            max_drawdown_pct=22.0,
            execution_reliability=90.0,
            system_health=80.0,
        )
        assert result.decision == GoNoGoDecision.HOLD
        assert any("drawdown" in r.lower() for r in result.reasons)

    def test_no_go_with_high_ruin_and_low_score(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=55.0,
            max_drawdown_pct=10.0,
            risk_of_ruin_pct=35.0,
        )
        assert result.decision == GoNoGoDecision.NO_GO

    def test_evaluate_with_inputs_object(self):
        engine = GoNoGoEngine()
        inputs = ReadinessInputs(
            signal_consistency=0.8,
            max_drawdown_pct=5.0,
            failover_success_rate=100.0,
        )
        result = engine.evaluate(inputs=inputs)
        assert result.readiness_score >= 70

    def test_result_contains_details(self):
        engine = GoNoGoEngine()
        result = engine.evaluate(
            readiness_score=90.0,
            max_drawdown_pct=5.0,
            execution_reliability=98.0,
        )
        d = result.to_dict()
        assert "decision" in d
        assert "readiness_score" in d
        assert "reasons" in d
        assert "details" in d

    def test_classify_method(self):
        engine = GoNoGoEngine()
        assert engine._classify(95).value == "advanced"
        assert engine._classify(85).value == "strong_candidate"
        assert engine._classify(70).value == "paper_ready"
        assert engine._classify(50).value == "unstable"
        assert engine._classify(0).value == "not_ready"
