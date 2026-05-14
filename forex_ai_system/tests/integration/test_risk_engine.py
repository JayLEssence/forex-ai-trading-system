from __future__ import annotations

import pytest

from forex_ai_system.config import get_settings
from forex_ai_system.risk_management import RiskManager
from forex_ai_system.risk_management.circuit_breaker import CircuitBreaker


@pytest.fixture(autouse=True)
def _setup_env():
    get_settings.cache_clear()


@pytest.mark.integration
class TestRiskEngine:
    async def test_risk_manager_end_to_end(self):
        manager = RiskManager()
        result = await manager.validate_trade(
            symbol="EURUSD",
            direction="buy",
            volume=0.1,
            price=1.1000,
            user_id=1,
            account_id=1,
        )
        assert isinstance(result, dict)
        assert "passed" in result or "allowed" in result

    async def test_circuit_breaker_state_transitions(self):
        cb = CircuitBreaker()
        initial = cb.summary()
        assert "can_trade" in initial

        cb.record_trade(pnl=50, symbol="EURUSD", direction="buy", volume=0.1)
        healthy = cb.summary()
        assert isinstance(healthy, dict)

    async def test_risk_summary_generation(self):
        manager = RiskManager()
        summary = await manager.get_risk_summary(user_id=1, account_id=1)
        assert summary is not None
        assert isinstance(summary, dict)
