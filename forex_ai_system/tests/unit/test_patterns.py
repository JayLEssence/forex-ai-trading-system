import numpy as np
import pandas as pd
import pytest

from forex_ai_system.ai_engine.pattern_detector import PatternDetector


@pytest.fixture
def trend_data():
    np.random.seed(42)
    n = 100
    trend = np.linspace(0, 5, n)
    noise = np.random.randn(n) * 0.5
    price = 100 + trend + noise
    return pd.DataFrame({
        "open": price + np.random.randn(n) * 0.1,
        "high": price + abs(np.random.randn(n)) * 0.3 + 0.1,
        "low": price - abs(np.random.randn(n)) * 0.3 - 0.1,
        "close": price + np.random.randn(n) * 0.1,
        "volume": np.random.randint(1000, 10000, n),
    })


class TestPatternDetector:
    def setup_method(self):
        self.detector = PatternDetector()

    def test_detect_doji(self, trend_data):
        result = self.detector._detect_doji(trend_data)
        assert result is None or result["pattern_name"] == "Doji"

    def test_detect_engulfing(self, trend_data):
        result = self.detector._detect_engulfing(trend_data)
        assert result is None or result["pattern_type"] == "reversal"

    def test_detect_hammer(self, trend_data):
        result = self.detector._detect_hammer(trend_data)
        assert result is None or result["pattern_name"] == "Hammer"

    def test_detect_all(self, trend_data):
        patterns = self.detector.detect_all(trend_data)
        assert isinstance(patterns, list)
        for pattern in patterns:
            assert "pattern_name" in pattern
            assert "direction" in pattern
            assert "strength" in pattern
            assert 0 <= pattern["strength"] <= 1

    def test_candle_helpers(self, trend_data):
        candle = self.detector._get_candle(trend_data)
        assert candle is not None
        assert "open" in candle
        assert "high" in candle
        assert "low" in candle
        assert "close" in candle

        body = self.detector._body_size(candle)
        assert body >= 0

    def test_detect_morning_star(self, trend_data):
        result = self.detector._detect_morning_star(trend_data)
        assert result is None or result["direction"] == "buy"

    def test_detect_evening_star(self, trend_data):
        result = self.detector._detect_evening_star(trend_data)
        assert result is None or result["direction"] == "sell"
