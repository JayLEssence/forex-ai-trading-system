import numpy as np
import pandas as pd
import pytest

from forex_ai_system.indicators import TechnicalIndicatorCalculator


@pytest.fixture
def sample_data():
    np.random.seed(42)
    n = 200
    price = 100 * np.exp(np.cumsum(np.random.randn(n) * 0.01))
    return pd.DataFrame({
        "open": price * (1 + np.random.randn(n) * 0.001),
        "high": price * (1 + abs(np.random.randn(n)) * 0.002),
        "low": price * (1 - abs(np.random.randn(n)) * 0.002),
        "close": price * (1 + np.random.randn(n) * 0.001),
        "volume": np.random.randint(1000, 10000, n),
    })


class TestTechnicalIndicatorCalculator:
    def setup_method(self):
        self.calc = TechnicalIndicatorCalculator()

    def test_calculate_rsi(self, sample_data):
        result = self.calc._calculate_rsi(sample_data)
        assert "rsi" in result
        assert 0 <= result["rsi"] <= 100
        assert result["rsi_signal"] in ("buy", "sell", "neutral")

    def test_calculate_macd(self, sample_data):
        result = self.calc._calculate_macd(sample_data)
        assert "macd" in result
        assert "macd_signal" in result
        assert "macd_histogram" in result
        assert result["macd_direction"] in ("buy", "sell", "neutral")

    def test_calculate_moving_averages(self, sample_data):
        result = self.calc._calculate_moving_averages(sample_data)
        assert "sma_20" in result
        assert "ema_9" in result
        assert "ema_21" in result
        assert "ema_signal" in result

    def test_calculate_bollinger_bands(self, sample_data):
        result = self.calc._calculate_bollinger_bands(sample_data)
        assert "bb_upper" in result
        assert "bb_lower" in result
        assert "bb_mid" in result
        assert "bb_signal" in result
        assert 0 <= result["bb_position"] <= 1

    def test_calculate_atr(self, sample_data):
        result = self.calc._calculate_atr(sample_data)
        assert "atr" in result
        assert result["atr"] >= 0

    def test_calculate_stochastic(self, sample_data):
        result = self.calc._calculate_stochastic(sample_data)
        assert "stoch_k" in result
        assert "stoch_d" in result

    def test_calculate_adx(self, sample_data):
        result = self.calc._calculate_adx(sample_data)
        assert "adx" in result
        assert result["adx"] >= 0

    def test_calculate_all(self, sample_data):
        result = self.calc.calculate_all(sample_data)
        assert "rsi" in result
        assert "macd" in result
        assert "sma_20" in result
        assert "bb_upper" in result
        assert "atr" in result
        assert "signals" in result
        assert "summary" in result
