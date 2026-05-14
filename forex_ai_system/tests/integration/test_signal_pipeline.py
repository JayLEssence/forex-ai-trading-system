from __future__ import annotations

import pytest

from forex_ai_system.ai_engine.signal_generator import SignalGenerator
from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory
from forex_ai_system.risk_management import RiskManager
from forex_ai_system.trading_engine.execution import TradeExecutor


@pytest.fixture(autouse=True)
def _setup_env():
    get_settings.cache_clear()


@pytest.mark.integration
class TestSignalPipeline:
    async def test_signal_generation_to_execution_flow(self):
        generator = SignalGenerator()
        provider = DataProviderFactory.create_provider()
        executor = TradeExecutor()

        rates = await provider.get_rates("EURUSD", "1h", 500)
        assert rates is not None, "Market data provider should return rates"

        signal = await generator.generate_signal("EURUSD", "1h", use_ml=False, use_sentiment=False)
        assert signal is not None
        assert signal.symbol == "EURUSD"
        assert signal.direction in ("buy", "sell", "neutral")
        assert 0 <= signal.confidence <= 1.0
        assert 0 <= signal.edge_strength_score <= 100

        if signal.direction != "neutral":
            signal_dict = {
                "symbol": signal.symbol,
                "direction": signal.direction,
                "entry_price": signal.entry_price,
                "stop_loss": signal.stop_loss,
                "take_profit": signal.take_profit,
                "volume": 0.1,
                "strength": signal.strength,
            }
            result = await executor.execute_signal(signal_dict, user_id=1, account_id=1)
            assert result is not None
            assert hasattr(result, "success")

    async def test_risk_validation_integration(self):
        risk_manager = RiskManager()
        result = await risk_manager.validate_trade(
            symbol="EURUSD",
            direction="buy",
            volume=0.1,
            price=1.1000,
            user_id=1,
            account_id=1,
        )
        assert result is not None
        assert "allowed" in result
        assert "checks" in result

    async def test_multi_symbol_signal_generation(self):
        generator = SignalGenerator()
        symbols = ["EURUSD", "GBPUSD", "USDJPY"]
        for symbol in symbols:
            signal = await generator.generate_signal(symbol, "1h", use_ml=False, use_sentiment=False)
            assert signal is not None
            assert signal.symbol == symbol
            assert signal.direction in ("buy", "sell", "neutral")
