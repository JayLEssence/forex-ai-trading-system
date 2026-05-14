from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class CompoundDecision(StrEnum):
    INCREASE = "INCREASE"
    MAINTAIN = "MAINTAIN"
    DECREASE = "DECREASE"
    PAUSE = "PAUSE"


@dataclass
class CompoundingState:
    base_multiplier: float = 1.0
    ema_multiplier: float = 1.0
    smoothing_period: int = 10
    max_growth_per_cycle: float = 0.05
    max_total_multiplier: float = 3.0
    min_total_multiplier: float = 0.1
    trades_since_last_increase: int = 0
    performance_window: int = 30
    min_positive_trades_for_growth: int = 20
    consecutive_declines: int = 0
    peak_multiplier: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_multiplier": round(self.base_multiplier, 4),
            "ema_multiplier": round(self.ema_multiplier, 4),
            "trades_since_last_increase": self.trades_since_last_increase,
            "consecutive_declines": self.consecutive_declines,
            "peak_multiplier": round(self.peak_multiplier, 4),
        }


@dataclass
class CompoundResult:
    decision: CompoundDecision
    new_multiplier: float
    previous_multiplier: float
    reason: str
    window_performance: float
    positive_ratio: float
    ema_value: float
    is_risky: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision.value,
            "new_multiplier": round(self.new_multiplier, 4),
            "previous_multiplier": round(self.previous_multiplier, 4),
            "reason": self.reason,
            "window_performance": round(self.window_performance, 6),
            "positive_ratio": round(self.positive_ratio, 4),
            "ema_value": round(self.ema_value, 4),
            "is_risky": self.is_risky,
        }


class CompoundingEngine:
    def __init__(self, state: CompoundingState | None = None):
        self._state = state or CompoundingState()
        self._trade_results: list[float] = []

    def record_trade(self, profit_pct: float) -> None:
        self._trade_results.append(profit_pct)
        if len(self._trade_results) > self._state.performance_window * 3:
            self._trade_results = self._trade_results[-self._state.performance_window * 3:]
        self._state.trades_since_last_increase += 1
        if profit_pct < 0:
            self._state.consecutive_declines += 1
        else:
            self._state.consecutive_declines = 0

    def evaluate(self) -> CompoundResult:
        perf_window = self._state.performance_window
        enough = len(self._trade_results) >= perf_window
        window = self._trade_results[-perf_window:] if enough else self._trade_results
        if not window:
            return CompoundResult(
                decision=CompoundDecision.MAINTAIN,
                new_multiplier=self._state.ema_multiplier,
                previous_multiplier=self._state.ema_multiplier,
                reason="Not enough trade data",
                window_performance=0.0,
                positive_ratio=0.0,
                ema_value=self._state.ema_multiplier,
                is_risky=False,
            )

        window_performance = sum(window)
        positive_trades = sum(1 for r in window if r > 0)
        positive_ratio = positive_trades / len(window) if window else 0
        prev_mult = self._state.ema_multiplier

        if self._state.consecutive_declines >= 5:
            reduction = 1.0 - (self._state.consecutive_declines * 0.05)
            new_raw = self._state.ema_multiplier * max(0.5, reduction)
            self._state.ema_multiplier = self._ema(new_raw)
            return CompoundResult(
                decision=CompoundDecision.DECREASE,
                new_multiplier=self._state.ema_multiplier,
                previous_multiplier=prev_mult,
                reason=(
                    f"Declining performance:"
                    f" {self._state.consecutive_declines} consecutive declines"
                ),
                window_performance=window_performance,
                positive_ratio=positive_ratio,
                ema_value=self._state.ema_multiplier,
                is_risky=True,
            )

        if window_performance < 0:
            reduction = 1.0 - abs(window_performance) * 5
            new_raw = self._state.ema_multiplier * max(0.5, reduction)
            self._state.ema_multiplier = self._ema(new_raw)
            return CompoundResult(
                decision=CompoundDecision.DECREASE,
                new_multiplier=self._state.ema_multiplier,
                previous_multiplier=prev_mult,
                reason=f"Negative window performance: {window_performance:.4f}",
                window_performance=window_performance,
                positive_ratio=positive_ratio,
                ema_value=self._state.ema_multiplier,
                is_risky=True,
            )

        if (
            window_performance > 0
            and positive_trades >= self._state.min_positive_trades_for_growth
            and self._state.trades_since_last_increase >= 5
            and self._state.ema_multiplier < self._state.max_total_multiplier
        ):
            growth = min(self._state.max_growth_per_cycle, window_performance * 0.5)
            new_raw = self._state.ema_multiplier * (1.0 + growth)
            new_raw = min(self._state.max_total_multiplier, new_raw)
            self._state.ema_multiplier = self._ema(new_raw)
            self._state.trades_since_last_increase = 0
            return CompoundResult(
                decision=CompoundDecision.INCREASE,
                new_multiplier=self._state.ema_multiplier,
                previous_multiplier=prev_mult,
                reason=f"Positive performance: {window_performance:.4f} over {len(window)} trades",
                window_performance=window_performance,
                positive_ratio=positive_ratio,
                ema_value=self._state.ema_multiplier,
                is_risky=False,
            )

        if self._state.ema_multiplier > self._state.peak_multiplier:
            self._state.peak_multiplier = self._state.ema_multiplier

        return CompoundResult(
            decision=CompoundDecision.MAINTAIN,
            new_multiplier=self._state.ema_multiplier,
            previous_multiplier=prev_mult,
            reason="Conditions not met for compounding change",
            window_performance=window_performance,
            positive_ratio=positive_ratio,
            ema_value=self._state.ema_multiplier,
            is_risky=False,
        )

    def _ema(self, new_value: float) -> float:
        alpha = 2.0 / (self._state.smoothing_period + 1.0)
        smoothed = new_value * alpha + self._state.ema_multiplier * (1.0 - alpha)
        return max(
            self._state.min_total_multiplier,
            min(self._state.max_total_multiplier, smoothed),
        )

    def get_effective_multiplier(self) -> float:
        return self._state.ema_multiplier

    def reset(self) -> None:
        self._trade_results.clear()
        self._state = CompoundingState()
        logger.info("CompoundingEngine reset")

    def get_state(self) -> CompoundingState:
        return self._state
