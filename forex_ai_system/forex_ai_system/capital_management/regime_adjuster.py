from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class MarketRegime(StrEnum):
    TRENDING = "TRENDING"
    RANGING = "RANGING"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    LOW_VOLATILITY = "LOW_VOLATILITY"
    UNKNOWN = "UNKNOWN"


@dataclass
class RegimeAllocation:
    regime: MarketRegime
    ai_allocation_pct: float
    mean_reversion_pct: float
    trend_following_pct: float
    risk_per_trade_pct: float
    max_position_size_mult: float
    description: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "regime": self.regime.value,
            "ai_allocation_pct": self.ai_allocation_pct,
            "mean_reversion_pct": self.mean_reversion_pct,
            "trend_following_pct": self.trend_following_pct,
            "risk_per_trade_pct": self.risk_per_trade_pct,
            "max_position_size_mult": self.max_position_size_mult,
            "description": self.description,
        }


REGIME_MAP: dict[MarketRegime, RegimeAllocation] = {
    MarketRegime.TRENDING: RegimeAllocation(
        regime=MarketRegime.TRENDING,
        ai_allocation_pct=70.0,
        mean_reversion_pct=10.0,
        trend_following_pct=20.0,
        risk_per_trade_pct=1.5,
        max_position_size_mult=1.2,
        description="Trending market: favor AI and trend strategies, moderate risk",
    ),
    MarketRegime.RANGING: RegimeAllocation(
        regime=MarketRegime.RANGING,
        ai_allocation_pct=30.0,
        mean_reversion_pct=50.0,
        trend_following_pct=20.0,
        risk_per_trade_pct=0.8,
        max_position_size_mult=0.7,
        description="Ranging market: reduce ML, prefer mean reversion, lower risk",
    ),
    MarketRegime.HIGH_VOLATILITY: RegimeAllocation(
        regime=MarketRegime.HIGH_VOLATILITY,
        ai_allocation_pct=20.0,
        mean_reversion_pct=20.0,
        trend_following_pct=60.0,
        risk_per_trade_pct=0.5,
        max_position_size_mult=0.4,
        description="High volatility: prioritize capital protection, minimal exposure",
    ),
    MarketRegime.LOW_VOLATILITY: RegimeAllocation(
        regime=MarketRegime.LOW_VOLATILITY,
        ai_allocation_pct=60.0,
        mean_reversion_pct=20.0,
        trend_following_pct=20.0,
        risk_per_trade_pct=1.2,
        max_position_size_mult=1.0,
        description="Low volatility: allow controlled scaling, balanced allocation",
    ),
    MarketRegime.UNKNOWN: RegimeAllocation(
        regime=MarketRegime.UNKNOWN,
        ai_allocation_pct=40.0,
        mean_reversion_pct=30.0,
        trend_following_pct=30.0,
        risk_per_trade_pct=0.8,
        max_position_size_mult=0.7,
        description="Unknown regime: conservative allocation, waiting for clarity",
    ),
}


class RegimeAwareCapitalAdjuster:
    def __init__(self, atr_window: int = 20, price_history_window: int = 50):
        self._atr_window = atr_window
        self._price_history_window = price_history_window
        self._price_history: list[float] = []
        self._current_regime = MarketRegime.UNKNOWN
        self._regime_history: list[tuple[float, MarketRegime]] = []

    def record_price(self, price: float) -> None:
        self._price_history.append(price)
        if len(self._price_history) > self._price_history_window * 2:
            self._price_history = self._price_history[-self._price_history_window * 2:]

    def detect_regime(self) -> MarketRegime:
        if len(self._price_history) < self._atr_window:
            return MarketRegime.UNKNOWN

        atr = self._compute_atr()
        atr = self._compute_atr()
        price_sum = sum(self._price_history[-self._atr_window:])
        normalized_atr = atr / (price_sum / self._atr_window) if self._price_history else 0
        trend_strength = self._compute_trend_strength()

        if normalized_atr > 0.02:
            regime = MarketRegime.HIGH_VOLATILITY
        elif normalized_atr < 0.003:
            regime = MarketRegime.LOW_VOLATILITY
        elif abs(trend_strength) > 0.5:
            regime = MarketRegime.TRENDING
        else:
            regime = MarketRegime.RANGING

        if regime != self._current_regime:
            self._regime_history.append((time.time(), regime))
            self._current_regime = regime
            logger.info(
                "Market regime detected: %s (ATR=%.6f, trend=%.3f)",
                regime.value, atr, trend_strength,
            )

        return regime

    def _compute_atr(self) -> float:
        if len(self._price_history) < 2:
            return 0.0
        ranges = []
        for i in range(1, min(self._atr_window + 1, len(self._price_history))):
            ranges.append(abs(self._price_history[-i] - self._price_history[-i - 1]))
        return sum(ranges) / len(ranges) if ranges else 0.0

    def _compute_trend_strength(self) -> float:
        if len(self._price_history) < self._atr_window * 2:
            return 0.0
        first_half = self._price_history[:len(self._price_history) // 2]
        second_half = self._price_history[len(self._price_history) // 2:]
        avg_first = sum(first_half) / len(first_half)
        avg_second = sum(second_half) / len(second_half)
        if avg_first == 0:
            return 0.0
        raw_trend = (avg_second - avg_first) / avg_first
        return math.tanh(raw_trend * 10)

    def get_allocation(self) -> RegimeAllocation:
        regime = self.detect_regime()
        return REGIME_MAP.get(regime, REGIME_MAP[MarketRegime.UNKNOWN])

    def get_risk_adjustment(self) -> float:
        regime = self.detect_regime()
        allocation = REGIME_MAP.get(regime, REGIME_MAP[MarketRegime.UNKNOWN])
        return allocation.risk_per_trade_pct / 2.0

    def get_position_size_multiplier(self) -> float:
        regime = self.detect_regime()
        allocation = REGIME_MAP.get(regime, REGIME_MAP[MarketRegime.UNKNOWN])
        return allocation.max_position_size_mult

    def get_regime_history(self) -> list[dict[str, Any]]:
        return [
            {"timestamp": t, "regime": r.value}
            for t, r in self._regime_history[-50:]
        ]

    def reset(self) -> None:
        self._price_history.clear()
        self._current_regime = MarketRegime.UNKNOWN
        self._regime_history.clear()
        logger.info("RegimeAwareCapitalAdjuster reset")
