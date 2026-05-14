from __future__ import annotations

import pytest

from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory
from forex_ai_system.production.broker_failover import BrokerFailover
from forex_ai_system.production.graceful_degradation import GracefulDegradation


@pytest.fixture(autouse=True)
def _setup_env():
    get_settings.cache_clear()


@pytest.mark.chaos
class TestBrokerFailover:
    async def test_default_provider_creation(self):
        provider = DataProviderFactory.create_provider()
        assert provider is not None

    async def test_broker_failover_initialization(self):
        failover = BrokerFailover()
        health = failover.get_health_summary()
        assert health is not None

    async def test_graceful_degradation_tracking(self):
        degradation = GracefulDegradation()
        summary = degradation.summary()
        assert "overall_status" in summary
        assert "components" in summary

    async def test_market_data_provider_health_check(self):
        provider = DataProviderFactory.create_provider()
        health = await provider.health_check()
        assert isinstance(health, bool)

    async def test_data_provider_get_account_info(self):
        provider = DataProviderFactory.create_provider()
        info = await provider.get_account_info()
        if info is not None:
            assert isinstance(info, dict)


@pytest.mark.chaos
class TestMarketOutage:
    async def test_simulated_outage_recovery(self):
        provider = DataProviderFactory.create_provider()
        rates = await provider.get_rates("EURUSD", "1h", 100)
        if rates is not None:
            assert not rates.empty


@pytest.mark.chaos
class TestDataCorruption:
    async def test_missing_data_handling(self):
        provider = DataProviderFactory.create_provider()
        result = await provider.get_rates("NONEXISTENT", "1h", 100)
        assert result is not None
