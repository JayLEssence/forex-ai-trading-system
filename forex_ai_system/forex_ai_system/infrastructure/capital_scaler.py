from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class ScalingDirection(StrEnum):
    INCREASE = "INCREASE"
    DECREASE = "DECREASE"
    FREEZE = "FREEZE"
    REVERT_TO_MINIMUM = "REVERT_TO_MINIMUM"


@dataclass
class ScalingDecision:
    direction: ScalingDirection
    scale_factor: float
    reason: str
    current_drawdown: float
    performance_trend: float
    volatility_regime: str
    timestamp: float
    new_position_size_pct: float = 0.0
    is_allowed: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "direction": self.direction.value,
            "scale_factor": self.scale_factor,
            "reason": self.reason,
            "current_drawdown": self.current_drawdown,
            "performance_trend": self.performance_trend,
            "volatility_regime": self.volatility_regime,
            "timestamp": self.timestamp,
            "new_position_size_pct": self.new_position_size_pct,
            "is_allowed": self.is_allowed,
        }


@dataclass
class CapitalScalingState:
    base_position_size_pct: float = 2.0
    current_multiplier: float = 1.0
    min_multiplier: float = 0.1
    max_multiplier: float = 3.0
    increase_step: float = 0.05
    decrease_step: float = 0.20
    drawdown_threshold_increase: float = 5.0
    drawdown_threshold_decrease: float = 10.0
    drawdown_threshold_freeze: float = 15.0
    drawdown_threshold_minimum: float = 20.0
    consecutive_wins_for_increase: int = 5
    performance_window: int = 20
    stability_period_seconds: float = 3600.0
    frozen_until: float = 0.0
    freeze_duration_seconds: float = 7200.0
    consecutive_losses: int = 0
    consecutive_wins: int = 0
    performance_history: list[float] = field(default_factory=list)
    decision_history: list[ScalingDecision] = field(default_factory=list)
    scaling_enabled: bool = True
    max_daily_increases: int = 2
    increases_today: int = 0
    last_increase_day: int = 0


class CapitalScalingController:
    def __init__(
        self,
        state: CapitalScalingState | None = None,
        eval_interval: float = 300.0,
    ):
        self._state = state or CapitalScalingState()
        self._eval_interval = eval_interval
        self._running = False
        self._eval_task: asyncio.Task | None = None

    async def start(self) -> None:
        self._running = True
        self._eval_task = asyncio.create_task(self._scaling_loop())
        logger.info("CapitalScalingController started (interval=%ds)", self._eval_interval)

    async def stop(self) -> None:
        self._running = False
        if self._eval_task:
            self._eval_task.cancel()
            try:
                await self._eval_task
            except asyncio.CancelledError:
                pass
        logger.info("CapitalScalingController stopped")

    @property
    def effective_position_size_pct(self) -> float:
        return round(self._state.base_position_size_pct * self._state.current_multiplier, 4)

    def record_trade_outcome(self, profit_pct: float) -> None:
        self._state.performance_history.append(profit_pct)
        if len(self._state.performance_history) > self._state.performance_window * 2:
            self._state.performance_history = self._state.performance_history[
                -self._state.performance_window * 2 :
            ]

        if profit_pct > 0:
            self._state.consecutive_wins += 1
            self._state.consecutive_losses = 0
        else:
            self._state.consecutive_losses += 1
            self._state.consecutive_wins = 0

    def evaluate_scaling(self, current_drawdown: float) -> ScalingDecision:
        if not self._state.scaling_enabled:
            return ScalingDecision(
                direction=ScalingDirection.FREEZE,
                scale_factor=1.0,
                reason="Scaling disabled",
                current_drawdown=current_drawdown,
                performance_trend=0.0,
                volatility_regime="unknown",
                timestamp=time.time(),
                new_position_size_pct=self.effective_position_size_pct,
                is_allowed=True,
            )

        trend = self._compute_performance_trend()
        vol_regime = self._estimate_volatility_regime()
        today = time.gmtime().tm_yday

        if current_drawdown >= self._state.drawdown_threshold_minimum:
            self._state.current_multiplier = self._state.min_multiplier
            self._freeze()
            return ScalingDecision(
                direction=ScalingDirection.REVERT_TO_MINIMUM,
                scale_factor=self._state.min_multiplier,
                reason=f"Drawdown {current_drawdown:.1f}% >= minimum threshold {self._state.drawdown_threshold_minimum}%",  # noqa: E501
                current_drawdown=current_drawdown,
                performance_trend=trend,
                volatility_regime=vol_regime,
                timestamp=time.time(),
                new_position_size_pct=self.effective_position_size_pct,
            )

        if current_drawdown >= self._state.drawdown_threshold_freeze:
            self._freeze()
            return ScalingDecision(
                direction=ScalingDirection.FREEZE,
                scale_factor=self._state.current_multiplier,
                reason=f"Drawdown {current_drawdown:.1f}% >= freeze threshold {self._state.drawdown_threshold_freeze}%",  # noqa: E501
                current_drawdown=current_drawdown,
                performance_trend=trend,
                volatility_regime=vol_regime,
                timestamp=time.time(),
                new_position_size_pct=self.effective_position_size_pct,
                is_allowed=False,
            )

        if time.time() < self._state.frozen_until:
            return ScalingDecision(
                direction=ScalingDirection.FREEZE,
                scale_factor=self._state.current_multiplier,
                reason=f"Scaling frozen until {self._state.frozen_until}",
                current_drawdown=current_drawdown,
                performance_trend=trend,
                volatility_regime=vol_regime,
                timestamp=time.time(),
                new_position_size_pct=self.effective_position_size_pct,
                is_allowed=False,
            )

        if current_drawdown >= self._state.drawdown_threshold_decrease:
            reduction = max(
                self._state.decrease_step,
                (current_drawdown - self._state.drawdown_threshold_decrease) / 100.0,
            )
            new_mult = max(
                self._state.min_multiplier, self._state.current_multiplier * (1.0 - reduction)
            )
            self._state.current_multiplier = new_mult
            return ScalingDecision(
                direction=ScalingDirection.DECREASE,
                scale_factor=new_mult,
                reason=f"Drawdown {current_drawdown:.1f}% >= decrease threshold {self._state.drawdown_threshold_decrease}%",  # noqa: E501
                current_drawdown=current_drawdown,
                performance_trend=trend,
                volatility_regime=vol_regime,
                timestamp=time.time(),
                new_position_size_pct=self.effective_position_size_pct,
            )

        if (
            trend > 0
            and self._state.consecutive_wins >= self._state.consecutive_wins_for_increase
            and self._state.current_multiplier < self._state.max_multiplier
            and vol_regime != "high"
        ):
            if today != self._state.last_increase_day:
                self._state.increases_today = 0
                self._state.last_increase_day = today

            if self._state.increases_today < self._state.max_daily_increases:
                new_mult = min(
                    self._state.max_multiplier,
                    self._state.current_multiplier * (1.0 + self._state.increase_step),
                )
                self._state.current_multiplier = new_mult
                self._state.increases_today += 1
                return ScalingDecision(
                    direction=ScalingDirection.INCREASE,
                    scale_factor=new_mult,
                    reason=f"Performance trend positive ({trend:+.2f}), {self._state.consecutive_wins} consecutive wins",  # noqa: E501
                    current_drawdown=current_drawdown,
                    performance_trend=trend,
                    volatility_regime=vol_regime,
                    timestamp=time.time(),
                    new_position_size_pct=self.effective_position_size_pct,
                )

        return ScalingDecision(
            direction=ScalingDirection.FREEZE,
            scale_factor=self._state.current_multiplier,
            reason="No scaling action needed",
            current_drawdown=current_drawdown,
            performance_trend=trend,
            volatility_regime=vol_regime,
            timestamp=time.time(),
            new_position_size_pct=self.effective_position_size_pct,
        )

    def _compute_performance_trend(self) -> float:
        if len(self._state.performance_history) < 5:
            return 0.0
        recent = self._state.performance_history[
            -min(self._state.performance_window, len(self._state.performance_history)) :
        ]
        if len(recent) < 2:
            return 0.0
        half = len(recent) // 2
        first_half = sum(recent[:half]) / half if half > 0 else 0
        second_half = sum(recent[half:]) / len(recent[half:]) if len(recent[half:]) > 0 else 0
        return second_half - first_half

    def _estimate_volatility_regime(self) -> str:
        if len(self._state.performance_history) < 10:
            return "unknown"
        recent = self._state.performance_history[-20:]
        mean = sum(recent) / len(recent)
        variance = sum((p - mean) ** 2 for p in recent) / len(recent)
        std = variance**0.5
        if std > 0.02:
            return "high"
        if std > 0.01:
            return "medium"
        return "low"

    def _freeze(self) -> None:
        self._state.frozen_until = time.time() + self._state.freeze_duration_seconds
        logger.info("Scaling frozen for %.1f seconds", self._state.freeze_duration_seconds)

    def reset_scaling(self) -> None:
        self._state.current_multiplier = 1.0
        self._state.consecutive_wins = 0
        self._state.consecutive_losses = 0
        self._state.frozen_until = 0.0
        self._state.increases_today = 0
        logger.info("Scaling state reset to baseline")

    def get_state(self) -> CapitalScalingState:
        return self._state

    def set_state(self, state: CapitalScalingState) -> None:
        self._state = state
        logger.info(
            "Scaling state updated: multiplier=%.2f, frozen=%s",
            state.current_multiplier,
            state.frozen_until > time.time(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "effective_position_size_pct": self.effective_position_size_pct,
            "base_position_size_pct": self._state.base_position_size_pct,
            "current_multiplier": self._state.current_multiplier,
            "min_multiplier": self._state.min_multiplier,
            "max_multiplier": self._state.max_multiplier,
            "consecutive_wins": self._state.consecutive_wins,
            "consecutive_losses": self._state.consecutive_losses,
            "frozen": time.time() < self._state.frozen_until,
            "frozen_until": self._state.frozen_until,
            "increases_today": self._state.increases_today,
            "scaling_enabled": self._state.scaling_enabled,
            "performance_history_length": len(self._state.performance_history),
            "decision_history_length": len(self._state.decision_history),
        }

    async def _scaling_loop(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(self._eval_interval)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Scaling evaluation loop error")
                await asyncio.sleep(self._eval_interval)
