from __future__ import annotations

import time

import pytest

from forex_ai_system.capital_management.capital_allocation import (
    CapitalAllocationEngine,
    CapitalBucket,
)
from forex_ai_system.capital_management.compounding_engine import (
    CompoundDecision,
    CompoundingEngine,
)
from forex_ai_system.capital_management.drawdown_protection import (
    DrawdownLimitSet,
    DrawdownProtectionSystem,
    ProtectionAction,
)
from forex_ai_system.capital_management.equity_curve_controller import (
    EquityCurveControlSystem,
    EquityRegime,
)
from forex_ai_system.capital_management.metrics_tracker import CapitalMetricsTracker
from forex_ai_system.capital_management.orchestrator import (
    CapitalManagementOrchestrator,
    CapitalMode,
)
from forex_ai_system.capital_management.position_sizing_adaptive import (
    AdaptivePositionSizer,
    AdaptiveSizingConfig,
)
from forex_ai_system.capital_management.regime_adjuster import (
    MarketRegime,
    RegimeAwareCapitalAdjuster,
)
from forex_ai_system.capital_management.risk_of_ruin import RiskOfRuinConfig, RiskOfRuinModel
from forex_ai_system.capital_management.safety_override import (
    CapitalSafetyOverrideSystem,
    OverrideTrigger,
)
from forex_ai_system.capital_management.strategy_weighting import (
    StrategyCapitalWeighting,
)


class TestRiskOfRuinModel:
    def test_default_config(self):
        model = RiskOfRuinModel()
        assert model.win_rate == 0.55
        assert model.reward_to_risk == 1.5

    def test_win_rate_from_trades(self):
        model = RiskOfRuinModel()
        for _ in range(10):
            model.record_trade(0.01)
        for _ in range(5):
            model.record_trade(-0.01)
        assert model.win_rate == pytest.approx(10 / 15, 0.01)

    def test_compute_ruin_low_risk(self):
        model = RiskOfRuinModel(RiskOfRuinConfig(win_rate=0.7, risk_per_trade_pct=0.5))
        result = model.compute_ruin(10000.0)
        assert result.probability_pct < 20
        assert result.risk_level == "LOW"

    def test_compute_ruin_high_risk(self):
        model = RiskOfRuinModel(
            RiskOfRuinConfig(win_rate=0.3, risk_per_trade_pct=5.0, max_consecutive_losses=15)
        )
        result = model.compute_ruin(10000.0)
        assert result.probability_pct > 20
        assert result.risk_level in ("HIGH", "CRITICAL", "ELEVATED")

    def test_compute_ruin_critical(self):
        model = RiskOfRuinModel(
            RiskOfRuinConfig(win_rate=0.2, risk_per_trade_pct=10.0, max_consecutive_losses=20)
        )
        result = model.compute_ruin(10000.0)
        assert result.risk_level == "CRITICAL"

    def test_max_safe_risk(self):
        model = RiskOfRuinModel(RiskOfRuinConfig(win_rate=0.6, risk_per_trade_pct=2.0))
        safe = model.compute_max_safe_risk(target_ruin_prob=5.0)
        assert 0 < safe <= 2.0

    def test_reset(self):
        model = RiskOfRuinModel()
        model.record_trade(0.01)
        model.reset()
        assert model.win_rate == 0.55

    def test_to_dict(self):
        model = RiskOfRuinModel()
        result = model.compute_ruin(10000.0)
        d = result.to_dict()
        assert "probability_pct" in d
        assert "risk_level" in d
        assert "recommended_action" in d


class TestCapitalAllocationEngine:
    def test_default_allocations(self):
        engine = CapitalAllocationEngine(total_capital=10000.0)
        assert engine.core_capital == 7000.0
        assert engine.growth_capital == 2000.0
        assert engine.experimental_capital == 1000.0

    def test_get_allocation(self):
        engine = CapitalAllocationEngine(total_capital=10000.0)
        alloc = engine.get_allocation(CapitalBucket.CORE)
        assert alloc.bucket == CapitalBucket.CORE
        assert alloc.allocated_pct == 70.0

    def test_set_bucket_pct(self):
        engine = CapitalAllocationEngine(total_capital=10000.0)
        engine.set_bucket_pct(CapitalBucket.CORE, 0.5)
        total = sum(engine._allocation[b]["pct"] for b in CapitalBucket)
        assert pytest.approx(total, 0.001) == 1.0
        assert engine.core_capital < 10000.0

    def test_emergency_reduction(self):
        engine = CapitalAllocationEngine(total_capital=10000.0)
        engine.apply_emergency_reduction(0.5)
        total = sum(
            engine._allocation[b]["pct"] for b in CapitalBucket
        )
        assert pytest.approx(total, 0.001) == 1.0

    def test_restore_normal(self):
        engine = CapitalAllocationEngine(total_capital=10000.0)
        engine.apply_emergency_reduction(0.5)
        engine.restore_normal()
        assert engine.core_capital == 7000.0

    def test_activate_bucket(self):
        engine = CapitalAllocationEngine(total_capital=10000.0)
        engine.activate_bucket(CapitalBucket.EXPERIMENTAL, False)
        alloc = engine.get_allocation(CapitalBucket.EXPERIMENTAL)
        assert not alloc.is_active

    def test_get_summary(self):
        engine = CapitalAllocationEngine(total_capital=10000.0)
        summary = engine.get_summary()
        assert summary["total_capital"] == 10000.0
        assert summary["core"]["pct"] == 70.0

    def test_get_bucket_for_strategy(self):
        engine = CapitalAllocationEngine(total_capital=10000.0)
        bucket = engine.get_bucket_for_strategy("SMA_CROSSOVER")
        assert bucket == CapitalBucket.CORE


class TestAdaptivePositionSizer:
    def test_default_calculate(self):
        sizer = AdaptivePositionSizer(AdaptiveSizingConfig())
        result = sizer.calculate(balance=10000.0, atr=0.001, edge_score=50.0, confidence=0.5)
        assert result.lot_size >= 0.01
        assert result.lot_size <= 10.0
        assert result.confidence_mult > 0
        assert result.edge_mult > 0
        assert result.atr_mult > 0

    def test_high_confidence_increases_lot(self):
        config = AdaptiveSizingConfig(base_lot_size=0.01)
        sizer = AdaptivePositionSizer(config)
        low = sizer.calculate(balance=10000.0, atr=0.001, edge_score=20.0, confidence=0.2)
        high = sizer.calculate(balance=10000.0, atr=0.001, edge_score=90.0, confidence=0.9)
        assert high.lot_size >= low.lot_size

    def test_high_drawdown_reduces_lot(self):
        sizer = AdaptivePositionSizer(AdaptiveSizingConfig())
        normal = sizer.calculate(
            balance=10000.0, atr=0.001, edge_score=50.0, confidence=0.5, current_drawdown=0.0,
        )
        stressed = sizer.calculate(
            balance=10000.0, atr=0.001, edge_score=50.0, confidence=0.5, current_drawdown=20.0,
        )
        assert stressed.lot_size <= normal.lot_size

    def test_low_stability_reduces_lot(self):
        config = AdaptiveSizingConfig(stability_threshold=85.0)
        sizer = AdaptivePositionSizer(config)
        for _ in range(50):
            sizer.record_trade(-0.01)
        result = sizer.calculate(balance=10000.0, atr=0.001, edge_score=50.0, confidence=0.5)
        assert result.lot_size < 0.1

    def test_record_trade_updates_state(self):
        sizer = AdaptivePositionSizer(AdaptiveSizingConfig())
        sizer.record_trade(0.01)
        sizer.record_trade(-0.01)
        sizer.record_trade(0.01)
        assert len(sizer._trade_history) == 3

    def test_reset(self):
        sizer = AdaptivePositionSizer(AdaptiveSizingConfig())
        sizer.record_trade(0.01)
        sizer.reset()
        result = sizer.calculate(balance=10000.0, atr=0.001, edge_score=50.0, confidence=0.5)
        assert result.lot_size > 0

    def test_to_dict(self):
        sizer = AdaptivePositionSizer(AdaptiveSizingConfig())
        result = sizer.calculate(balance=10000.0, atr=0.001, edge_score=50.0, confidence=0.5)
        d = result.to_dict()
        assert "lot_size" in d
        assert "multipliers" in d
        assert len(d["multipliers"]) == 5


class TestEquityCurveControlSystem:
    def test_initial_unknown(self):
        ctrl = EquityCurveControlSystem()
        state = ctrl.analyze()
        assert state.regime == EquityRegime.UNKNOWN

    def test_healthy_growth_detection(self):
        ctrl = EquityCurveControlSystem()
        for i in range(30):
            ctrl.record_trade(0.005, 10000 + i * 50)
        state = ctrl.analyze()
        assert state.regime in (EquityRegime.HEALTHY_GROWTH, EquityRegime.STEADY_ACCUMULATION)

    def test_sharp_drawdown_detection(self):
        ctrl = EquityCurveControlSystem()
        ctrl.record_trade(0.01, 10000)
        for i in range(5):
            ctrl.record_trade(-0.03, 10000 - (i + 1) * 300)
        state = ctrl.analyze()
        assert state.regime == EquityRegime.SHARP_DRAWDOWN

    def test_volatility_clustering(self):
        ctrl = EquityCurveControlSystem()
        for i in range(6):
            ctrl.record_trade(-0.03, 10000)
            ctrl.record_trade(0.03 if i % 2 == 0 else -0.03, 10000)
        state = ctrl.analyze()
        assert state.regime == EquityRegime.VOLATILITY_CLUSTERING

    def test_stagnation(self):
        ctrl = EquityCurveControlSystem()
        for i in range(25):
            ctrl.record_trade(0.001 if i % 2 == 0 else -0.001, 10000)
        state = ctrl.analyze()
        assert state.regime == EquityRegime.STAGNATION

    def test_risk_multiplier_sharp_drawdown(self):
        ctrl = EquityCurveControlSystem()
        for i in range(5):
            ctrl.record_trade(-0.03, 10000 - (i + 1) * 300)
        assert ctrl.get_risk_multiplier() == 0.25

    def test_risk_multiplier_healthy(self):
        ctrl = EquityCurveControlSystem()
        for i in range(30):
            ctrl.record_trade(0.005, 10000 + i * 50)
        assert ctrl.get_risk_multiplier() == 1.0

    def test_reset(self):
        ctrl = EquityCurveControlSystem()
        ctrl.record_trade(0.01, 10000)
        ctrl.reset()
        state = ctrl.analyze()
        assert state.regime == EquityRegime.UNKNOWN


class TestDrawdownProtectionSystem:
    def test_initial_normal(self):
        dd = DrawdownProtectionSystem()
        result = dd.evaluate(10000.0)
        assert result.action == ProtectionAction.NORMAL

    def test_daily_limit_breach(self):
        dd = DrawdownProtectionSystem(DrawdownLimitSet(max_daily_drawdown_pct=5.0))
        for _ in range(5):
            dd.record_trade(-0.015, 10000)
        result = dd.evaluate(10000 - 750)
        assert result.action in (ProtectionAction.REDUCE_75, ProtectionAction.REDUCE_50)

    def test_total_drawdown_emergency(self):
        dd = DrawdownProtectionSystem(DrawdownLimitSet(max_total_drawdown_pct=15.0))
        dd.set_initial_balance(10000.0)
        result = dd.evaluate(8000.0)
        assert result.action == ProtectionAction.EMERGENCY_HALT

    def test_weekly_limit_safe_mode(self):
        dd = DrawdownProtectionSystem(DrawdownLimitSet(max_weekly_drawdown_pct=10.0))
        dd.set_initial_balance(10000.0)
        for _ in range(3):
            dd.record_trade(-0.04, 10000)
        result = dd.evaluate(8800.0)
        assert result.action == ProtectionAction.SAFE_MODE

    def test_cooldown_active(self):
        dd = DrawdownProtectionSystem()
        dd._cooldown_until = time.time() + 3600
        result = dd.evaluate(10000.0)
        assert result.cooldown_remaining > 0

    def test_reset_cooldown(self):
        dd = DrawdownProtectionSystem()
        dd._cooldown_until = time.time() + 3600
        dd.reset_cooldown()
        assert dd._cooldown_until == 0.0

    def test_reset(self):
        dd = DrawdownProtectionSystem()
        dd.record_trade(-0.01, 10000)
        dd.reset()
        assert len(dd._daily_pnl) == 0


class TestCompoundingEngine:
    def test_initial_state(self):
        engine = CompoundingEngine()
        assert engine.get_effective_multiplier() == 1.0

    def test_increase_after_good_trades(self):
        engine = CompoundingEngine()
        for _ in range(25):
            engine.record_trade(0.01)
        result = engine.evaluate()
        assert result.decision == CompoundDecision.INCREASE

    def test_decrease_on_negative_window(self):
        engine = CompoundingEngine()
        for _ in range(10):
            engine.record_trade(-0.01)
        result = engine.evaluate()
        assert result.decision == CompoundDecision.DECREASE

    def test_maintain_insufficient_data(self):
        engine = CompoundingEngine()
        result = engine.evaluate()
        assert result.decision == CompoundDecision.MAINTAIN

    def test_ema_smoothing(self):
        engine = CompoundingEngine()
        engine.record_trade(0.01)
        raw = 2.0
        smoothed = engine._ema(raw)
        assert 1.0 <= smoothed <= 3.0

    def test_consecutive_declines(self):
        engine = CompoundingEngine()
        for _ in range(6):
            engine.record_trade(-0.01)
        result = engine.evaluate()
        assert result.decision == CompoundDecision.DECREASE

    def test_reset(self):
        engine = CompoundingEngine()
        for _ in range(25):
            engine.record_trade(0.01)
        engine.evaluate()
        engine.reset()
        assert engine.get_effective_multiplier() == 1.0

    def test_get_state(self):
        engine = CompoundingEngine()
        state = engine.get_state()
        assert state.ema_multiplier == 1.0


class TestRegimeAwareCapitalAdjuster:
    def test_initial_unknown(self):
        adjuster = RegimeAwareCapitalAdjuster()
        regime = adjuster.detect_regime()
        assert regime == MarketRegime.UNKNOWN

    def test_trending_detection(self):
        adjuster = RegimeAwareCapitalAdjuster(atr_window=10)
        for i in range(100):
            adjuster.record_price(1.0 + i * 0.005)
        regime = adjuster.detect_regime()
        assert regime == MarketRegime.TRENDING

    def test_ranging_detection(self):
        adjuster = RegimeAwareCapitalAdjuster(atr_window=10)
        base = 1.0
        for i in range(100):
            adjuster.record_price(base + (i % 10) * 0.002)
        regime = adjuster.detect_regime()
        assert regime == MarketRegime.RANGING

    def test_get_allocation(self):
        adjuster = RegimeAwareCapitalAdjuster()
        for i in range(100):
            adjuster.record_price(1.0 + i * 0.001)
        alloc = adjuster.get_allocation()
        assert alloc.risk_per_trade_pct > 0

    def test_get_risk_adjustment(self):
        adjuster = RegimeAwareCapitalAdjuster()
        adj = adjuster.get_risk_adjustment()
        assert 0 < adj <= 1.5

    def test_reset(self):
        adjuster = RegimeAwareCapitalAdjuster()
        adjuster.record_price(1.0)
        adjuster.reset()
        regime = adjuster.detect_regime()
        assert regime == MarketRegime.UNKNOWN


class TestStrategyCapitalWeighting:
    def test_default_weights(self):
        w = StrategyCapitalWeighting()
        summary = w.get_summary()
        assert len(summary) == 4
        for name, data in summary.items():
            assert data["weight"] == 0.25
            assert data["active"]

    def test_record_trade_updates(self):
        w = StrategyCapitalWeighting()
        w.record_trade("AI_SIGNAL_ENGINE", 0.01, 60.0)
        summary = w.get_summary()
        assert summary["AI_SIGNAL_ENGINE"]["trade_count"] == 1

    def test_weights_change_after_trades(self):
        w = StrategyCapitalWeighting()
        for _ in range(20):
            w.record_trade("AI_SIGNAL_ENGINE", 0.01, 70.0)
            w.record_trade("SMA_CROSSOVER", -0.01, 30.0)
        decision = w.compute_weights("TRENDING")
        ai_weight = next(
            sw.weight for sw in decision.weights if sw.name == "AI_SIGNAL_ENGINE"
        )
        sma_weight = next(
            sw.weight for sw in decision.weights if sw.name == "SMA_CROSSOVER"
        )
        assert ai_weight > sma_weight

    def test_set_active(self):
        w = StrategyCapitalWeighting()
        w.set_active("RSI_STRATEGY", False)
        summary = w.get_summary()
        assert not summary["RSI_STRATEGY"]["active"]

    def test_regime_compatibility(self):
        w = StrategyCapitalWeighting()
        compat = w._regime_compatibility("RSI_STRATEGY", "RANGING")
        assert compat == 0.8

    def test_get_strategy_risk_contribution(self):
        w = StrategyCapitalWeighting()
        w.record_trade("AI_SIGNAL_ENGINE", 0.01, 70.0)
        contributions = w.get_strategy_risk_contribution()
        assert len(contributions) == 4

    def test_reset(self):
        w = StrategyCapitalWeighting()
        w.record_trade("AI_SIGNAL_ENGINE", 0.01, 70.0)
        w.reset()
        summary = w.get_summary()
        assert summary["AI_SIGNAL_ENGINE"]["trade_count"] == 0


class TestCapitalSafetyOverrideSystem:
    def test_initial_inactive(self):
        safety = CapitalSafetyOverrideSystem()
        state = safety.get_state()
        assert not state.is_active

    def test_rapid_drawdown_triggers(self):
        safety = CapitalSafetyOverrideSystem()
        result = safety.evaluate(
            current_drawdown=10.0,
            risk_of_ruin_pct=5.0,
            system_health=90.0,
        )
        assert result.is_active
        assert result.triggered_by == OverrideTrigger.RAPID_DRAWDOWN_SPIKE

    def test_consecutive_losses_triggers(self):
        safety = CapitalSafetyOverrideSystem()
        for _ in range(8):
            safety.record_trade(-0.01)
        result = safety.evaluate(
            current_drawdown=0.0,
            risk_of_ruin_pct=5.0,
            system_health=90.0,
        )
        assert result.is_active

    def test_ruin_surge_triggers(self):
        safety = CapitalSafetyOverrideSystem()
        result = safety.evaluate(
            current_drawdown=0.0,
            risk_of_ruin_pct=45.0,
            system_health=90.0,
        )
        assert result.is_active
        assert result.triggered_by == OverrideTrigger.RISK_OF_RUIN_SURGE

    def test_system_instability_triggers(self):
        safety = CapitalSafetyOverrideSystem()
        result = safety.evaluate(
            current_drawdown=0.0,
            risk_of_ruin_pct=5.0,
            system_health=25.0,
        )
        assert result.is_active
        assert result.triggered_by == OverrideTrigger.SYSTEM_INSTABILITY

    def test_manual_override(self):
        safety = CapitalSafetyOverrideSystem()
        safety.manual_override("test_reason")
        assert safety.get_state().is_active

    def test_resolve(self):
        safety = CapitalSafetyOverrideSystem()
        safety.manual_override("test")
        safety.resolve("user")
        state = safety.get_state()
        assert state.resolved

    def test_get_state_dict(self):
        safety = CapitalSafetyOverrideSystem()
        state = safety.get_state()
        d = state.to_dict()
        assert "is_active" in d

    def test_reset(self):
        safety = CapitalSafetyOverrideSystem()
        safety.manual_override("test")
        safety.reset()
        assert not safety.get_state().is_active


class TestCapitalMetricsTracker:
    def test_initial_state(self):
        tracker = CapitalMetricsTracker()
        metrics = tracker.compute_rolling()
        assert metrics.total_trades == 0

    def test_after_trades(self):
        tracker = CapitalMetricsTracker()
        for _ in range(10):
            tracker.record_trade(0.01, 10000, 10000)
        metrics = tracker.compute_rolling()
        assert metrics.total_trades == 10
        assert metrics.win_rate == 1.0

    def test_mixed_trades(self):
        tracker = CapitalMetricsTracker()
        for _ in range(7):
            tracker.record_trade(0.01, 10000, 10000)
        for _ in range(3):
            tracker.record_trade(-0.005, 9900, 9900)
        metrics = tracker.compute_rolling()
        assert metrics.total_trades == 10
        assert metrics.win_rate == 0.7
        assert metrics.profit_factor > 0

    def test_snapshot(self):
        tracker = CapitalMetricsTracker()
        for _ in range(5):
            tracker.record_trade(0.01, 10000, 10000)
        snap = tracker.take_snapshot(balance=10000.0, equity=10000.0, risk_of_ruin_pct=5.0)
        assert snap.balance == 10000.0
        assert snap.rolling_metrics.total_trades == 5

    def test_get_snapshots(self):
        tracker = CapitalMetricsTracker()
        for _ in range(5):
            tracker.record_trade(0.01, 10000, 10000)
            tracker.take_snapshot(balance=10000.0, equity=10000.0, risk_of_ruin_pct=5.0)
        snaps = tracker.get_snapshots(limit=3)
        assert len(snaps) <= 5

    def test_reset(self):
        tracker = CapitalMetricsTracker()
        tracker.record_trade(0.01, 10000, 10000)
        tracker.reset()
        metrics = tracker.compute_rolling()
        assert metrics.total_trades == 0

    def test_exposure_estimate(self):
        tracker = CapitalMetricsTracker()
        for _ in range(20):
            tracker.record_trade(0.01, 10000, 10000)
        metrics = tracker.compute_rolling()
        assert metrics.exposure_level > 0


class TestCapitalManagementOrchestrator:
    def test_initial_state(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        assert orch.state.mode == CapitalMode.NORMAL
        assert orch.state.total_balance == 10000.0

    def test_record_trade_updates_state(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch.record_trade(profit_pct=0.01, balance=10100.0, equity=10100.0)
        assert orch.state.total_trades == 1
        assert orch.state.consecutive_wins == 1

    def test_record_trade_loss(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch.record_trade(profit_pct=-0.01, balance=9900.0, equity=9900.0)
        assert orch.state.consecutive_losses == 1

    def test_set_balance(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch.set_balance(15000.0)
        assert orch.state.total_balance == 15000.0
        assert orch.state.peak_balance == 15000.0

    def test_set_balance_lower_does_not_change_peak(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch.set_balance(8000.0)
        assert orch.state.peak_balance == 10000.0

    def test_evaluate_normal(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        state = orch.evaluate()
        assert state.mode == CapitalMode.NORMAL

    def test_evaluate_cautious_on_ruin(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        for _ in range(3):
            orch.record_trade(profit_pct=-0.005, balance=9900.0, equity=9900.0)
        for _ in range(7):
            orch.record_trade(profit_pct=0.01, balance=10050.0, equity=10050.0)
        state = orch.evaluate()
        assert state.mode == CapitalMode.NORMAL

    def test_get_effective_risk_emergency(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch._state.mode = CapitalMode.EMERGENCY
        assert orch.get_effective_risk_per_trade() == 0.0

    def test_get_effective_risk_normal(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch._state.mode = CapitalMode.NORMAL
        risk = orch.get_effective_risk_per_trade()
        assert risk > 0

    def test_get_effective_lot_size(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        result = orch.get_effective_lot_size(atr=0.001, edge_score=50.0, confidence=0.5)
        assert "lot_size" in result
        assert "risk_percent" in result
        assert result["lot_size"] >= 0.01

    def test_get_comprehensive_status(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        status = orch.get_comprehensive_status()
        assert "state" in status
        assert "risk_of_ruin" in status
        assert "equity_curve" in status
        assert "market_regime" in status
        assert "rolling_metrics" in status
        assert "safety_override" in status
        assert "drawdown_protection" in status
        assert "capital_allocation" in status
        assert "compounding" in status
        assert "strategy_weights" in status
        assert "effective_risk_pct" in status

    def test_reset_all(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch.record_trade(profit_pct=0.01, balance=10100.0, equity=10100.0)
        orch.reset_all()
        assert orch.state.total_trades == 0
        assert orch.state.mode == CapitalMode.NORMAL

    def test_record_price(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch.record_price(1.0)
        regime = orch.regime_adjuster.detect_regime()
        assert regime is not None

    def test_compute_system_health(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        health = orch._compute_system_health()
        assert 0 <= health <= 100

    def test_compute_drawdown(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0)
        orch.set_balance(8000.0)
        dd = orch._compute_drawdown()
        assert dd == pytest.approx(20.0, 0.1)

    @pytest.mark.asyncio
    async def test_start_stop(self):
        orch = CapitalManagementOrchestrator(initial_balance=10000.0, eval_interval=0.1)
        await orch.start()
        assert orch._running
        await orch.stop()
        assert not orch._running
