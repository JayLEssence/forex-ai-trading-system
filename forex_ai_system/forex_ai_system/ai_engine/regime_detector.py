from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


class RegimeDetector:
    def __init__(self):
        self.volatility_period = 20
        self.trend_period = 50
        self.momentum_period = 14

    def detect_regime(
        self, df: pd.DataFrame, indicators: dict[str, Any]
    ) -> dict[str, Any]:
        if len(df) < self.trend_period:
            return {
                "regime": "insufficient_data",
                "confidence": 0.0,
                "volatility_state": "unknown",
                "trend_state": "unknown",
                "momentum_state": "unknown",
                "volatility": 0.0,
                "trend_strength": 0.0,
                "momentum": 0.0,
                "mean_reversion_probability": 0.0,
                "breakout_probability": 0.0,
                "recommended_strategy": "neutral",
                "risk_adjustment": 1.0,
            }

        volatility = self._calculate_volatility(df)
        trend_strength = self._calculate_trend_strength(df)
        momentum = self._calculate_momentum(df)
        mean_reversion_prob = self._calculate_mean_reversion_prob(df, indicators)
        breakout_prob = self._calculate_breakout_prob(df)

        volatility_state = self._classify_volatility(volatility, df)
        trend_state = self._classify_trend(trend_strength)
        momentum_state = self._classify_momentum(momentum)

        regime = self._determine_regime(
            trend_strength, volatility, momentum, df, indicators
        )

        risk_adjustment = self._calculate_risk_adjustment(
            volatility, trend_strength, regime
        )

        recommended = self._recommend_strategy(regime)

        return {
            "regime": regime,
            "confidence": min(1.0, abs(trend_strength) * 0.5 + (1 - volatility) * 0.3 + 0.2),
            "volatility_state": volatility_state,
            "trend_state": trend_state,
            "momentum_state": momentum_state,
            "volatility": float(volatility),
            "trend_strength": float(trend_strength),
            "momentum": float(momentum),
            "mean_reversion_probability": float(mean_reversion_prob),
            "breakout_probability": float(breakout_prob),
            "recommended_strategy": recommended,
            "risk_adjustment": float(risk_adjustment),
        }

    def _calculate_volatility(self, df: pd.DataFrame) -> float:
        returns = df["close"].pct_change().dropna()
        if len(returns) < self.volatility_period:
            return float(returns.std()) if len(returns) > 1 else 0.0
        return float(returns.tail(self.volatility_period).std())

    def _calculate_trend_strength(self, df: pd.DataFrame) -> float:
        if len(df) < self.trend_period:
            return 0.0

        sma_short = df["close"].rolling(window=20).mean()
        sma_long = df["close"].rolling(window=self.trend_period).mean()

        if sma_long.iloc[-1] == 0:
            return 0.0

        diff = (sma_short.iloc[-1] - sma_long.iloc[-1]) / sma_long.iloc[-1]
        angle = diff * 100

        return float(np.clip(angle, -1, 1))

    def _calculate_momentum(self, df: pd.DataFrame) -> float:
        if len(df) < self.momentum_period:
            return 0.0
        roc = (df["close"].iloc[-1] - df["close"].iloc[-self.momentum_period]) / \
              df["close"].iloc[-self.momentum_period]
        return float(np.clip(roc * 100, -1, 1))

    def _calculate_mean_reversion_prob(self, df: pd.DataFrame, indicators: dict[str, Any]) -> float:
        if len(df) < 50:
            return 0.0

        bb_position = indicators.get("bb_position", 0.5)
        rsi = indicators.get("rsi", 50)

        rsi_extreme = max(0, 1 - abs(rsi - 50) / 50)
        bb_extreme = max(0, 1 - abs(bb_position - 0.5) * 2)

        prob = rsi_extreme * 0.5 + bb_extreme * 0.5
        return float(np.clip(prob, 0, 1))

    def _calculate_breakout_prob(self, df: pd.DataFrame) -> float:
        if len(df) < 50:
            return 0.0

        recent_high = df["high"].tail(20).max()
        recent_low = df["low"].tail(20).min()
        range_val = recent_high - recent_low

        if range_val == 0:
            return 0.0

        bb_width = (df["high"].rolling(20).max() - df["low"].rolling(20).min()) / df["close"].rolling(20).mean()

        # Narrowing range suggests breakout
        if len(bb_width) >= 10:
            recent_width = bb_width.iloc[-5:].mean()
            older_width = bb_width.iloc[-10:-5].mean()
            if older_width > 0:
                compression = 1 - (recent_width / older_width)
                return float(np.clip(compression, 0, 1))

        return 0.0

    def _classify_volatility(self, volatility: float, df: pd.DataFrame) -> str:
        if len(df) < self.volatility_period:
            return "normal"

        returns = df["close"].pct_change().dropna()
        hist_vol = returns.std() if len(returns) > 1 else 0
        if hist_vol == 0:
            return "normal"

        vol_ratio = volatility / hist_vol
        if vol_ratio > 1.5:
            return "high"
        elif vol_ratio < 0.5:
            return "low"
        return "normal"

    def _classify_trend(self, trend_strength: float) -> str:
        if trend_strength > 0.3:
            return "strong_bullish"
        elif trend_strength > 0.1:
            return "weak_bullish"
        elif trend_strength < -0.3:
            return "strong_bearish"
        elif trend_strength < -0.1:
            return "weak_bearish"
        return "neutral"

    def _classify_momentum(self, momentum: float) -> str:
        if momentum > 0.3:
            return "strong_positive"
        elif momentum > 0.1:
            return "positive"
        elif momentum < -0.3:
            return "strong_negative"
        elif momentum < -0.1:
            return "negative"
        return "neutral"

    def _determine_regime(
        self,
        trend_strength: float,
        volatility: float,
        momentum: float,
        df: pd.DataFrame,
        indicators: dict[str, Any],
    ) -> str:
        abs_trend = abs(trend_strength)

        if abs_trend > 0.3:
            if trend_strength > 0 and momentum > 0:
                return "strong_uptrend"
            elif trend_strength > 0:
                return "weak_uptrend"
            elif trend_strength < 0 and momentum < 0:
                return "strong_downtrend"
            else:
                return "weak_downtrend"

        if volatility > indicators.get("atr", 0.001) * 2:
            return "high_volatility"
        elif volatility < indicators.get("atr", 0.001) * 0.5:
            return "low_volatility"

        return "ranging"

    def _calculate_risk_adjustment(
        self, volatility: float, trend_strength: float, regime: str
    ) -> float:
        if regime in ("high_volatility",):
            return 0.5
        elif regime in ("strong_uptrend", "strong_downtrend"):
            return 1.2
        elif regime in ("weak_uptrend", "weak_downtrend"):
            return 0.8
        return 1.0

    def _recommend_strategy(self, regime: str) -> str:
        strategy_map = {
            "strong_uptrend": "trend_following",
            "weak_uptrend": "trend_following",
            "strong_downtrend": "trend_following",
            "weak_downtrend": "trend_following",
            "ranging": "mean_reversion",
            "high_volatility": "breakout",
            "low_volatility": "scalping",
        }
        return strategy_map.get(regime, "neutral")
