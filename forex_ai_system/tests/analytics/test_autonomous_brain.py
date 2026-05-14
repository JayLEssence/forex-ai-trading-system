from __future__ import annotations

from datetime import UTC, datetime

import pytest

from forex_ai_system.analytics.attribution_report import (
    MARKET_REGIME_TRENDING,
    TRADING_SESSION_LONDON,
)
from forex_ai_system.core.autonomous_brain import (
    AutonomousBrain,
    AutonomousDecision,
    GlobalMemory,
    SafetyGateResult,
    autonomous_brain,
)


class TestAutonomousDecision:
    def test_decision_has_all_fields(self):
        d = AutonomousDecision(
            symbol="EURUSD",
            timestamp=datetime.now(UTC),
            selected_strategy="ai_signal_engine",
            direction="UP",
            confidence=75.0,
            edge_score=80,
            strategy_weight_snapshot={"global": {"ai_signal_engine": 0.4}},
            market_context={"regime": "trending", "session": "london"},
            reason="Test decision",
            fallback_used=False,
            learning_adjustment_applied=True,
            risk_check_passed=True,
        )
        assert d.symbol == "EURUSD"
        assert d.selected_strategy == "ai_signal_engine"
        assert d.direction == "UP"
        assert d.confidence == 75.0


class TestGlobalMemory:
    def test_add_trade(self):
        m = GlobalMemory()
        m.add_trade({"strategy": "ai_signal_engine", "win": True})
        assert len(m.trades) == 1

    def test_add_trade_max_size(self):
        m = GlobalMemory()
        for i in range(1100):
            m.add_trade({"strategy": "test", "win": True, "i": i})
        assert len(m.trades) == 1000
        assert m.trades[0]["i"] == 100

    def test_add_regime(self):
        m = GlobalMemory()
        m.add_regime("trending")
        assert len(m.regime_history) == 1

    def test_consecutive_losses_tracking(self):
        m = GlobalMemory()
        assert m.consecutive_losses == 0

    def test_strategy_performance_defaults(self):
        m = GlobalMemory()
        assert len(m.strategy_performance) == 0


class TestSafetyGateResult:
    def test_all_passed(self):
        s = SafetyGateResult(
            passed=True,
            checks={"drawdown": True, "volatility": True},
            reasons=[],
        )
        assert s.passed is True

    def test_failed_with_reasons(self):
        s = SafetyGateResult(
            passed=False,
            checks={"drawdown": False, "volatility": True},
            reasons=["drawdown exceeded"],
        )
        assert s.passed is False
        assert len(s.reasons) == 1


class TestAutonomousBrainInit:
    def test_default_initialization(self):
        brain = AutonomousBrain()
        assert brain._memory is not None
        assert brain._step_count == 0
        assert brain._closed_loop_count == 0
        assert brain._loop_enabled is True

    def test_global_instance_exists(self):
        assert autonomous_brain is not None


class TestBrainStep:
    @pytest.mark.asyncio
    async def test_step_returns_decision(self):
        brain = AutonomousBrain()
        decision = await brain.step("EURUSD", skip_safety=True)
        assert isinstance(decision, AutonomousDecision)
        assert decision.symbol == "EURUSD"
        assert decision.selected_strategy in (
            "ai_signal_engine", "sma_crossover", "rsi_only", "bollinger_reversion"
        )
        assert decision.direction in ("UP", "DOWN", "FLAT")
        assert isinstance(decision.confidence, float)
        assert isinstance(decision.execution_trace, list)
        assert len(decision.execution_trace) >= 3

    @pytest.mark.asyncio
    async def test_step_increments_counter(self):
        brain = AutonomousBrain()
        old = brain._step_count
        await brain.step("EURUSD", skip_safety=True)
        assert brain._step_count == old + 1

    @pytest.mark.asyncio
    async def test_step_with_override_context(self):
        brain = AutonomousBrain()
        decision = await brain.step(
            "EURUSD",
            skip_safety=True,
            override_regime=MARKET_REGIME_TRENDING,
            override_session=TRADING_SESSION_LONDON,
            override_price=1.1000,
        )
        assert decision.market_context["regime"] == MARKET_REGIME_TRENDING
        assert decision.market_context["session"] == TRADING_SESSION_LONDON

    @pytest.mark.asyncio
    async def test_multiple_steps_accumulate(self):
        brain = AutonomousBrain()
        d1 = await brain.step("EURUSD", skip_safety=True)
        d2 = await brain.step("EURUSD", skip_safety=True)
        assert d1.timestamp <= d2.timestamp
        assert len(brain._decision_history) == 2


class TestBrainRecordOutcome:
    @pytest.mark.asyncio
    async def test_record_win_updates_memory(self):
        brain = AutonomousBrain()
        decision = await brain.step("EURUSD", skip_safety=True)
        await brain.record_outcome(decision, win=True, profit_loss=50.0)
        assert brain._closed_loop_count == 1
        assert brain._memory.consecutive_losses == 0

    @pytest.mark.asyncio
    async def test_record_loss_increments_counter(self):
        brain = AutonomousBrain()
        decision = await brain.step("EURUSD", skip_safety=True)
        await brain.record_outcome(decision, win=False, profit_loss=-30.0)
        assert brain._memory.consecutive_losses == 1

    @pytest.mark.asyncio
    async def test_consecutive_losses_tracked(self):
        brain = AutonomousBrain()
        for i in range(3):
            d = await brain.step("EURUSD", skip_safety=True)
            await brain.record_outcome(d, win=False, profit_loss=-10.0)
        assert brain._memory.consecutive_losses == 3

    @pytest.mark.asyncio
    async def test_win_resets_loss_streak(self):
        brain = AutonomousBrain()
        for i in range(3):
            d = await brain.step("EURUSD", skip_safety=True)
            await brain.record_outcome(d, win=False, profit_loss=-10.0)
        d = await brain.step("EURUSD", skip_safety=True)
        await brain.record_outcome(d, win=True, profit_loss=50.0)
        assert brain._memory.consecutive_losses == 0


class TestBrainRunClosedLoop:
    @pytest.mark.asyncio
    async def test_run_closed_loop(self):
        brain = AutonomousBrain()
        outcomes = [
            {"win": True, "profit_loss": 10.0},
            {"win": False, "profit_loss": -5.0},
        ]
        results = await brain.run_closed_loop("EURUSD", num_steps=2, outcomes=outcomes)
        assert len(results) == 2
        assert brain._closed_loop_count == 2


class TestBrainStateAndPerformance:
    @pytest.mark.asyncio
    async def test_get_state_returns_fields(self):
        brain = AutonomousBrain()
        state = brain.get_state()
        assert "step_count" in state
        assert "memory" in state
        assert "weights" in state

    @pytest.mark.asyncio
    async def test_get_performance_returns_strategy_data(self):
        brain = AutonomousBrain()
        perf = brain.get_performance()
        assert "strategy_performance" in perf

    @pytest.mark.asyncio
    async def test_decision_history_records(self):
        brain = AutonomousBrain()
        await brain.step("EURUSD", skip_safety=True)
        history = brain.get_decision_history()
        assert len(history) >= 1
        assert history[0]["symbol"] == "EURUSD"

    @pytest.mark.asyncio
    async def test_decision_history_limit(self):
        brain = AutonomousBrain()
        for i in range(10):
            await brain.step("EURUSD", skip_safety=True)
        assert len(brain.get_decision_history(limit=3)) == 3


class TestBrainResetMemory:
    @pytest.mark.asyncio
    async def test_reset_clears_everything(self):
        brain = AutonomousBrain()
        await brain.step("EURUSD", skip_safety=True)
        await brain.record_outcome(
            await brain.step("EURUSD", skip_safety=True),
            win=True, profit_loss=10.0,
        )
        brain.reset_memory()
        assert brain._step_count == 0
        assert brain._closed_loop_count == 0
        assert len(brain._decision_history) == 0
        assert len(brain._memory.trades) == 0


class TestBrainLoopControl:
    def test_set_loop_enabled(self):
        brain = AutonomousBrain()
        assert brain._loop_enabled is True
        brain.set_loop_enabled(False)
        assert brain._loop_enabled is False


class TestMemoryStrategyPerformance:
    @pytest.mark.asyncio
    async def test_strategy_performance_updates(self):
        brain = AutonomousBrain()
        d = await brain.step("EURUSD", skip_safety=True)
        await brain.record_outcome(d, win=True, profit_loss=100.0)
        strat = d.selected_strategy
        perf = brain._memory.strategy_performance[strat]
        assert perf["trades"] == 1
        assert perf["wins"] == 1
        assert perf["total_pl"] == 100.0


class TestEdgeCase:
    @pytest.mark.asyncio
    async def test_step_without_prediction(self):
        brain = AutonomousBrain()
        decision = await brain.step("EURUSD", skip_safety=True)
        assert decision.edge_score >= 0

    @pytest.mark.asyncio
    async def test_empty_outcome_list(self):
        brain = AutonomousBrain()
        results = await brain.run_closed_loop("EURUSD", num_steps=3)
        assert len(results) == 3

    @pytest.mark.asyncio
    async def test_negative_profit_loss(self):
        brain = AutonomousBrain()
        d = await brain.step("EURUSD", skip_safety=True)
        await brain.record_outcome(d, win=False, profit_loss=-9999.0)
        assert brain._memory.current_balance < brain._memory.peak_balance
