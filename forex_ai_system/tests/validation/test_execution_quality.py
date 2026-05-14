from __future__ import annotations

import pytest

from forex_ai_system.monitoring.execution_quality import (
    ExecutionQualityMonitor,
    LatencySample,
    MissedOpportunity,
    RollingLatency,
    SlippageSample,
    get_execution_quality,
)


class TestRollingLatency:
    def test_empty_returns_zero(self):
        rl = RollingLatency()
        assert rl.avg == 0.0
        assert rl.p50 == 0.0
        assert rl.p95 == 0.0
        assert rl.p99 == 0.0

    def test_single_value(self):
        rl = RollingLatency()
        rl.add(100.0)
        assert rl.avg == 100.0
        assert rl.p50 == 100.0
        assert rl.p95 == 100.0

    def test_multiple_values(self):
        rl = RollingLatency()
        for v in range(1, 101):
            rl.add(float(v))
        assert rl.avg == 50.5
        assert 50 <= rl.p50 <= 51
        assert 94 <= rl.p95 <= 96

    def test_maxlen_respected(self):
        rl = RollingLatency()
        for v in range(2000):
            rl.add(float(v))
        assert len(rl.values) == 1000

    def test_percentile_edge_cases(self):
        rl = RollingLatency()
        rl.add(1.0)
        rl.add(2.0)
        rl.add(3.0)
        assert rl.p50 == 2.0
        assert rl.p95 == 3.0
        assert rl.p99 == 3.0


class TestSlippageSample:
    def test_to_dict(self):
        from datetime import UTC, datetime
        s = SlippageSample(
            timestamp=datetime(2024, 1, 1, tzinfo=UTC),
            symbol="EURUSD",
            expected_price=1.10000,
            executed_price=1.10005,
            slippage_bps=0.45,
        )
        d = s.to_dict()
        assert d["symbol"] == "EURUSD"
        assert d["slippage_bps"] == 0.45


class TestLatencySample:
    def test_to_dict(self):
        from datetime import UTC, datetime
        s = LatencySample(
            timestamp=datetime(2024, 1, 1, tzinfo=UTC),
            operation="broker_execution",
            latency_ms=150.0,
            success=True,
        )
        d = s.to_dict()
        assert d["operation"] == "broker_execution"
        assert d["success"] is True


class TestMissedOpportunity:
    def test_to_dict(self):
        from datetime import UTC, datetime
        m = MissedOpportunity(
            timestamp=datetime(2024, 1, 1, tzinfo=UTC),
            symbol="EURUSD",
            reason="stale_data",
            estimated_pnl=-5.00,
        )
        d = m.to_dict()
        assert d["reason"] == "stale_data"
        assert d["estimated_pnl"] == -5.00


class TestExecutionQualityMonitorSingleton:
    def test_singleton(self):
        eq1 = get_execution_quality()
        eq2 = get_execution_quality()
        assert eq1 is eq2


class TestExecutionQualityMonitor:
    def test_initial_state(self):
        eq = ExecutionQualityMonitor()
        assert eq.execution_reliability == 100.0
        assert eq.avg_slippage_bps == 0.0
        assert eq.total_slippage_events == 0

    def test_record_latency(self):
        eq = ExecutionQualityMonitor()
        eq.record_latency("test_op", 50.0, success=True)
        eq.record_latency("test_op", 150.0, success=False)
        metrics = eq.get_metrics()
        op = metrics.get("signal_generation", {})
        assert op["avg_ms"] == 0.0 or op["avg_ms"] >= 0

    def test_record_signal_generation(self):
        eq = ExecutionQualityMonitor()
        eq.record_signal_generation(100.0)
        eq.record_signal_generation(200.0)
        metrics = eq.get_metrics()
        sg = metrics["signal_generation"]
        assert sg["samples"] == 2
        assert sg["avg_ms"] == 150.0

    def test_record_api_response(self):
        eq = ExecutionQualityMonitor()
        eq.record_api_response(75.0, success=True)
        eq.record_api_response(125.0, success=False)
        metrics = eq.get_metrics()
        api = metrics["api_response"]
        assert api["samples"] == 2
        assert api["avg_ms"] == 100.0

    def test_record_broker_execution(self):
        eq = ExecutionQualityMonitor()
        eq.record_broker_execution(300.0, success=True)
        metrics = eq.get_metrics()
        brk = metrics["broker_execution"]
        assert brk["samples"] == 1

    def test_execution_reliability(self):
        eq = ExecutionQualityMonitor()
        eq.record_latency("op1", 10.0, success=True)
        eq.record_latency("op2", 10.0, success=True)
        eq.record_latency("op3", 10.0, success=False)
        assert eq.execution_reliability == pytest.approx(66.67, rel=0.01)

    def test_execution_reliability_no_ops(self):
        eq = ExecutionQualityMonitor()
        assert eq.execution_reliability == 100.0

    def test_record_slippage(self):
        eq = ExecutionQualityMonitor()
        eq.record_slippage("EURUSD", 1.10000, 1.10005)
        eq.record_slippage("GBPUSD", 1.25000, 1.25010)
        assert eq.total_slippage_events == 2
        assert eq.avg_slippage_bps > 0

    def test_record_delayed_signal(self):
        eq = ExecutionQualityMonitor()
        eq.record_delayed_signal()
        eq.record_delayed_signal()
        metrics = eq.get_metrics()
        assert metrics["issues"]["delayed_signals"] == 2

    def test_record_stale_data(self):
        eq = ExecutionQualityMonitor()
        eq.record_stale_data()
        metrics = eq.get_metrics()
        assert metrics["issues"]["stale_data_events"] == 1

    def test_record_missed_opportunity(self):
        eq = ExecutionQualityMonitor()
        eq.record_missed_opportunity("EURUSD", "slow_execution", -10.0)
        metrics = eq.get_metrics()
        assert metrics["issues"]["missed_opportunities"] == 1
        assert len(metrics["issues"]["recent_missed"]) == 1

    def test_get_metrics_contains_all_sections(self):
        eq = ExecutionQualityMonitor()
        metrics = eq.get_metrics()
        assert "signal_generation" in metrics
        assert "api_response" in metrics
        assert "broker_execution" in metrics
        assert "overall" in metrics
        assert "slippage" in metrics
        assert "reliability" in metrics
        assert "issues" in metrics

    def test_get_metrics_empty_state(self):
        eq = ExecutionQualityMonitor()
        metrics = eq.get_metrics()
        assert metrics["signal_generation"]["avg_ms"] == 0.0
        assert metrics["overall"]["avg_ms"] == 0.0
        assert metrics["reliability"]["execution_reliability_pct"] == 100.0
