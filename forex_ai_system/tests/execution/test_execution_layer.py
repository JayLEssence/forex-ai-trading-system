from __future__ import annotations

import pytest

from forex_ai_system.execution.audit_logger import AuditLogger
from forex_ai_system.execution.broker_interface import (
    OrderDirection,
    OrderRequest,
)
from forex_ai_system.execution.emergency_stop import (
    EmergencyStopReason,
    EmergencyStopSystem,
)
from forex_ai_system.execution.failover import (
    BrokerFailoverSystem,
    FailoverConfig,
)
from forex_ai_system.execution.latency_monitor import LatencyMonitor
from forex_ai_system.execution.position_sizing import (
    PositionSizingEngine,
    SizingResult,
)
from forex_ai_system.execution.safety_gate import (
    ExecutionSafetyGate,
)
from forex_ai_system.execution.simulated_adapter import SimulatedBrokerAdapter

# ── SimulatedBrokerAdapter Tests ──

class TestSimulatedBrokerAdapter:
    @pytest.fixture
    def adapter(self):
        return SimulatedBrokerAdapter(initial_balance=10000.0, latency_ms=0)

    async def test_connect(self, adapter):
        assert await adapter.connect()
        assert adapter.is_connected
        assert adapter.name == "simulated"

    async def test_place_order_buy(self, adapter):
        await adapter.connect()
        req = OrderRequest(symbol="EURUSD", direction=OrderDirection.BUY, volume=0.1)
        result = await adapter.place_order(req)
        assert result.success
        assert result.ticket is not None
        assert result.volume == 0.1
        assert result.price is not None

    async def test_place_order_sell(self, adapter):
        await adapter.connect()
        req = OrderRequest(symbol="GBPUSD", direction=OrderDirection.SELL, volume=0.2)
        result = await adapter.place_order(req)
        assert result.success
        assert result.ticket is not None

    async def test_get_positions_after_order(self, adapter):
        await adapter.connect()
        req = OrderRequest(symbol="EURUSD", direction=OrderDirection.BUY, volume=0.1)
        await adapter.place_order(req)
        positions = await adapter.get_positions()
        assert len(positions) == 1
        assert positions[0]["symbol"] == "EURUSD"
        assert positions[0]["volume"] == 0.1

    async def test_close_order(self, adapter):
        await adapter.connect()
        req = OrderRequest(symbol="EURUSD", direction=OrderDirection.BUY, volume=0.1)
        placed = await adapter.place_order(req)
        result = await adapter.close_order(placed.ticket)
        assert result.success
        assert result.ticket == placed.ticket

    async def test_close_nonexistent_order(self, adapter):
        await adapter.connect()
        result = await adapter.close_order(999999)
        assert not result.success
        assert result.error == "position_not_found"

    async def test_modify_order(self, adapter):
        await adapter.connect()
        req = OrderRequest(symbol="EURUSD", direction=OrderDirection.BUY, volume=0.1)
        placed = await adapter.place_order(req)
        result = await adapter.modify_order(placed.ticket, stop_loss=1.08, take_profit=1.09)
        assert result.success

    async def test_get_balance(self, adapter):
        await adapter.connect()
        balance = await adapter.get_balance()
        assert balance > 0

    async def test_check_connection_health(self, adapter):
        await adapter.connect()
        health = await adapter.check_connection_health()
        assert health["connected"]
        assert "simulated" in health["type"]

    async def test_close_all_positions(self, adapter):
        await adapter.connect()
        req1 = OrderRequest(symbol="EURUSD", direction=OrderDirection.BUY, volume=0.1)
        req2 = OrderRequest(symbol="GBPUSD", direction=OrderDirection.SELL, volume=0.1)
        await adapter.place_order(req1)
        await adapter.place_order(req2)
        results = await adapter.close_all_positions()
        assert len(results) == 2
        assert all(r.success for r in results)

    async def test_disconnect(self, adapter):
        await adapter.connect()
        assert await adapter.disconnect()
        assert not adapter.is_connected


# ── BrokerFailoverSystem Tests ──

class TestBrokerFailoverSystem:
    @pytest.fixture
    def adapters(self):
        return [SimulatedBrokerAdapter(initial_balance=10000.0, latency_ms=0)]

    @pytest.fixture
    def failover(self, adapters):
        config = FailoverConfig(max_retries=2, base_delay_ms=1)
        return BrokerFailoverSystem(adapters=adapters, config=config)

    async def test_current_adapter(self, failover):
        assert failover.current_adapter.name == "simulated"

    async def test_execute_order_success(self, failover):
        req = OrderRequest(symbol="EURUSD", direction=OrderDirection.BUY, volume=0.1)
        result = await failover.execute_order(req)
        assert result.success

    async def test_check_all_health(self, failover):
        snaps = await failover.check_all_health()
        assert len(snaps) == 1
        assert snaps[0].connected

    async def test_get_status(self, failover):
        status = failover.get_status()
        assert "current_broker" in status
        assert status["current_broker"] == "simulated"

    async def test_close_position(self, failover):
        req = OrderRequest(symbol="EURUSD", direction=OrderDirection.BUY, volume=0.1)
        placed = await failover.execute_order(req)
        result = await failover.close_position_via_failover(placed.ticket)
        assert result.success

    async def test_reset_failover(self, failover):
        await failover.reset_failover()
        assert failover.current_adapter.name == "simulated"

    async def test_start_stop_monitoring(self, failover):
        await failover.start_monitoring()
        await failover.stop_monitoring()

    async def test_raises_with_no_adapters(self):
        with pytest.raises(ValueError):
            BrokerFailoverSystem(adapters=[])

    async def test_events_list(self, failover):
        assert isinstance(failover.events, list)


# ── ExecutionSafetyGate Tests ──

class TestExecutionSafetyGate:
    @pytest.fixture
    def gate(self):
        return ExecutionSafetyGate()

    async def test_validate_all_pass(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD",
            direction="buy",
            volume=0.1,
        )
        assert passed
        assert len(results) == 10

    async def test_validate_risk_engine_blocked(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD", direction="buy", volume=0.1,
            risk_engine_approved=False, risk_engine_reason="max drawdown",
        )
        assert not passed
        assert not results[0].passed
        assert results[0].check_name == "risk_engine_approved"

    async def test_validate_broker_disconnected(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD", direction="buy", volume=0.1,
            broker_connected=False,
        )
        assert not passed
        assert not any(r.passed for r in results if r.check_name == "broker_connected")

    async def test_validate_high_drawdown(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD", direction="buy", volume=0.1,
            current_drawdown_pct=25.0,
        )
        assert not passed

    async def test_validate_consecutive_losses(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD", direction="buy", volume=0.1,
            consecutive_losses=10,
        )
        assert not passed

    async def test_validate_low_health(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD", direction="buy", volume=0.1,
            system_health_score=20,
        )
        assert not passed

    async def test_validate_high_volatility(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD", direction="buy", volume=0.1,
            volatility=0.01,
        )
        assert not passed

    async def test_validate_high_spread(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD", direction="buy", volume=0.1,
            spread=0.01,
        )
        assert not passed

    async def test_validate_disallowed_session(self, gate):
        passed, results = await gate.validate(
            symbol="EURUSD", direction="buy", volume=0.1,
            session="tokyo",
        )
        assert not passed

    async def test_validate_with_dict_context(self, gate):
        passed, results = await gate.validate_all({
            "symbol": "EURUSD",
            "direction": "buy",
            "volume": 0.1,
            "system_health_score": 90,
        })
        assert passed

    async def test_safety_history(self, gate):
        await gate.validate(symbol="EURUSD", direction="buy", volume=0.1)
        history = gate.history
        assert len(history) == 10
        assert all("check_name" in h for h in history)


# ── PositionSizingEngine Tests ──

class TestPositionSizingEngine:
    @pytest.fixture
    def engine(self):
        return PositionSizingEngine()

    def test_calculate_default(self, engine):
        result = engine.calculate(account_balance=10000.0)
        assert result.lot_size > 0
        assert result.risk_amount > 0
        assert isinstance(result, SizingResult)

    def test_calculate_high_confidence(self, engine):
        result = engine.calculate(account_balance=10000.0, confidence=0.95)
        assert result.lot_size > 0
        assert result.confidence_multiplier > 1.0

    def test_calculate_low_confidence(self, engine):
        result = engine.calculate(account_balance=10000.0, confidence=0.2)
        assert result.confidence_multiplier < 0.5

    def test_calculate_high_edge(self, engine):
        result = engine.calculate(account_balance=10000.0, edge_score=90)
        assert result.edge_multiplier > 1.0

    def test_calculate_low_edge(self, engine):
        result = engine.calculate(account_balance=10000.0, edge_score=10)
        assert result.edge_multiplier < 0.5

    def test_calculate_atr_scaling(self, engine):
        result = engine.calculate(account_balance=10000.0, atr=0.0001)
        assert result.atr_multiplier > 1.0

    def test_calculate_high_atr(self, engine):
        result = engine.calculate(account_balance=10000.0, atr=0.005)
        assert result.atr_multiplier < 1.0

    def test_calculate_respects_min_lot(self, engine):
        result = engine.calculate(account_balance=100.0, confidence=0.1)
        assert result.lot_size >= engine.config.min_lot_size

    def test_calculate_respects_max_lot(self, engine):
        result = engine.calculate(account_balance=1_000_000.0, confidence=1.0, edge_score=100)
        assert result.lot_size <= engine.config.max_lot_size

    def test_calculate_with_risk_multiplier(self, engine):
        result = engine.calculate(account_balance=10000.0, risk_multiplier=2.0)
        assert result.risk_percent > 0

    def test_to_dict(self, engine):
        result = engine.calculate(account_balance=10000.0)
        d = result.to_dict()
        assert "lot_size" in d
        assert "risk_amount" in d
        assert "warnings" in d


# ── LatencyMonitor Tests ──

class TestLatencyMonitor:
    @pytest.fixture
    def monitor(self):
        return LatencyMonitor(max_samples=100)

    def test_record(self, monitor):
        sample = monitor.record("place_order", 50.0, "EURUSD", True)
        assert sample.latency_ms == 50.0
        assert sample.operation == "place_order"
        assert monitor.order_count == 1

    def test_record_failure(self, monitor):
        monitor.record("place_order", 100.0, "EURUSD", False)
        assert monitor.failure_count == 1
        assert monitor.order_count == 1

    def test_multiple_records(self, monitor):
        for i in range(10):
            monitor.record("place_order", float(i * 10), "EURUSD", True)
        assert monitor.order_count == 10

    def test_latency_context(self, monitor):
        with monitor.record_execution("place_order", "EURUSD"):
            import time
            time.sleep(0.001)
        assert monitor.order_count == 1

    def test_latency_context_failure(self, monitor):
        with monitor.record_execution("close_order", "GBPUSD") as ctx:
            ctx.set_success(False)
        assert monitor.failure_count == 1


# ── AuditLogger Tests ──

class TestAuditLogger:
    @pytest.fixture
    def audit(self, tmp_path):
        return AuditLogger(log_dir=tmp_path)

    def test_log_trade_success(self, audit):
        entry = audit.log_trade(
            symbol="EURUSD",
            direction="buy",
            strategy_source="test",
            lot_size=0.1,
            entry_price=1.0850,
            success=True,
            ticket=12345,
        )
        assert entry.hash
        assert audit.total_entries == 1

    def test_log_trade_failure(self, audit):
        audit.log_trade(
            symbol="EURUSD",
            direction="sell",
            strategy_source="test",
            lot_size=0.1,
            entry_price=None,
            success=False,
            error="safety_gate_blocked",
        )
        assert audit.failed_entries == 1

    def test_hash_chain_integrity(self, audit):
        for sym, direction, size in [
            ("EURUSD", "buy", 0.1),
            ("GBPUSD", "sell", 0.2),
            ("USDJPY", "buy", 0.1),
        ]:
            audit.log_trade(
                symbol=sym,
                direction=direction,
                strategy_source="test",
                lot_size=size,
                success=True,
            )
        integrity = audit.get_chain_integrity()
        assert integrity["valid"]
        assert integrity["entries_checked"] == 3

    def test_get_recent(self, audit):
        for i in range(5):
            audit.log_trade(
                symbol="EURUSD", direction="buy", strategy_source="test",
                lot_size=0.1, success=True,
            )
        recent = audit.get_recent(limit=3)
        assert len(recent) == 3

    def test_get_stats(self, audit):
        stats = audit.get_stats()
        assert "total_entries" in stats
        assert "chain_valid" in stats
        assert stats["chain_valid"]

    def test_log_with_risk_checks_failed(self, audit):
        entry = audit.log_trade(
            symbol="EURUSD", direction="buy", strategy_source="test",
            lot_size=0.1, entry_price=1.08, success=False,
            risk_checks_passed=False,
            risk_checks_failed=["spread_acceptable", "broker_connected"],
        )
        assert entry.risk_checks_failed == ["spread_acceptable", "broker_connected"]
        assert not entry.risk_checks_passed


# ── EmergencyStopSystem Tests ──

class TestEmergencyStopSystem:
    @pytest.fixture
    def stop(self):
        return EmergencyStopSystem()

    async def test_initial_state(self, stop):
        assert not stop.is_engaged
        assert stop.state.reason == EmergencyStopReason.UNKNOWN

    async def test_engage(self, stop):
        state = await stop.engage(
            reason=EmergencyStopReason.MANUAL,
            triggered_by="test",
            details="unit test",
        )
        assert state.engaged
        assert state.reason == EmergencyStopReason.MANUAL
        assert stop.is_engaged

    async def test_engage_twice(self, stop):
        await stop.engage(reason=EmergencyStopReason.MANUAL)
        state = await stop.engage(reason=EmergencyStopReason.MANUAL)
        assert state.engaged

    async def test_resolve(self, stop):
        await stop.engage(reason=EmergencyStopReason.MANUAL, triggered_by="test")
        state = await stop.resolve(resolved_by="test")
        assert not state.engaged
        assert state.resolved_by == "test"

    async def test_resolve_when_not_engaged(self, stop):
        state = await stop.resolve()
        assert not state.engaged

    async def test_check_triggers_drawdown(self, stop):
        reason = await stop.check_triggers(drawdown_pct=30.0)
        assert reason == EmergencyStopReason.DRAWDOWN_BREACH

    async def test_check_triggers_health(self, stop):
        reason = await stop.check_triggers(system_health_score=20)
        assert reason == EmergencyStopReason.SYSTEM_HEALTH_CRITICAL

    async def test_check_triggers_volatility(self, stop):
        reason = await stop.check_triggers(volatility=0.01)
        assert reason == EmergencyStopReason.VOLATILITY_SPIKE

    async def test_check_triggers_broker(self, stop):
        reason = await stop.check_triggers(broker_connected=False)
        assert reason == EmergencyStopReason.BROKER_DISCONNECT

    async def test_check_triggers_consecutive_losses(self, stop):
        reason = await stop.check_triggers(consecutive_losses=10)
        assert reason == EmergencyStopReason.CONSECUTIVE_LOSSES

    async def test_check_triggers_none(self, stop):
        reason = await stop.check_triggers(
            drawdown_pct=5.0,
            system_health_score=90,
            volatility=0.0001,
            broker_connected=True,
            consecutive_losses=2,
        )
        assert reason is None

    async def test_history(self, stop):
        await stop.engage(reason=EmergencyStopReason.MANUAL, triggered_by="test")
        await stop.resolve(resolved_by="test")
        history = stop.history
        assert len(history) == 2

    async def test_get_dashboard_data(self, stop):
        await stop.engage(reason=EmergencyStopReason.MANUAL)
        data = stop.get_dashboard_data()
        assert "state" in data
        assert "recent_events" in data

    async def test_different_reasons(self, stop):
        reasons = [
            EmergencyStopReason.DRAWDOWN_BREACH,
            EmergencyStopReason.SYSTEM_HEALTH_CRITICAL,
            EmergencyStopReason.VOLATILITY_SPIKE,
            EmergencyStopReason.BROKER_DISCONNECT,
            EmergencyStopReason.RISK_ENGINE_FAILURE,
            EmergencyStopReason.CONSECUTIVE_LOSSES,
            EmergencyStopReason.DATA_CORRUPTION,
            EmergencyStopReason.MANUAL,
        ]
        for reason in reasons:
            state = await stop.engage(reason=reason, triggered_by="test")
            assert state.reason == reason
            await stop.resolve()
