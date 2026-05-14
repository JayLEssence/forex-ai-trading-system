from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class OverrideTrigger(StrEnum):
    RAPID_DRAWDOWN_SPIKE = "RAPID_DRAWDOWN_SPIKE"
    CONSECUTIVE_LOSSES_EXCEEDED = "CONSECUTIVE_LOSSES_EXCEEDED"
    RISK_OF_RUIN_SURGE = "RISK_OF_RUIN_SURGE"
    SYSTEM_INSTABILITY = "SYSTEM_INSTABILITY"
    DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT"
    BROKER_DISCONNECT = "BROKER_DISCONNECT"
    MANUAL_OVERRIDE = "MANUAL_OVERRIDE"


@dataclass
class SafetyOverrideState:
    is_active: bool
    triggered_by: OverrideTrigger | None = None
    reason: str = ""
    activated_at: float = 0.0
    min_position_size: bool = True
    compounding_disabled: bool = True
    force_sma_only: bool = True
    optimizer_frozen: bool = True
    auto_resolve_at: float = 0.0
    auto_resolve_after: float = 7200.0
    resolved: bool = False
    resolved_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_active": self.is_active,
            "triggered_by": self.triggered_by.value if self.triggered_by else None,
            "reason": self.reason,
            "activated_at": self.activated_at,
            "min_position_size": self.min_position_size,
            "compounding_disabled": self.compounding_disabled,
            "force_sma_only": self.force_sma_only,
            "optimizer_frozen": self.optimizer_frozen,
            "auto_resolve_at": self.auto_resolve_at,
            "auto_resolve_after": self.auto_resolve_after,
            "resolved": self.resolved,
            "resolved_at": self.resolved_at,
        }


class CapitalSafetyOverrideSystem:
    def __init__(self):
        self._state = SafetyOverrideState(is_active=False)
        self._history: list[dict[str, Any]] = []
        self._consecutive_losses: int = 0
        self._daily_pnl: list[float] = []
        self._max_daily_loss_pct: float = 5.0
        self._max_consecutive_losses: int = 7
        self._risk_of_ruin_threshold: float = 40.0
        self._drawdown_spike_threshold: float = 8.0
        self._previous_drawdown: float = 0.0

    def record_trade(self, profit_pct: float) -> None:
        if profit_pct < 0:
            self._consecutive_losses += 1
        else:
            self._consecutive_losses = 0
        self._daily_pnl.append(profit_pct)
        if len(self._daily_pnl) > 100:
            self._daily_pnl = self._daily_pnl[-100:]

    def evaluate(
        self,
        current_drawdown: float,
        risk_of_ruin_pct: float,
        system_health: float,
    ) -> SafetyOverrideState:
        if self._state.is_active and not self._state.resolved:
            if time.time() >= self._state.auto_resolve_at:
                self.resolve("Auto-resolve after cooldown")
            else:
                return self._state

        triggers: list[tuple[bool, OverrideTrigger, str]] = [
            (
                current_drawdown - self._previous_drawdown > self._drawdown_spike_threshold,
                OverrideTrigger.RAPID_DRAWDOWN_SPIKE,
                (
                    f"Rapid drawdown spike:"
                    f" {current_drawdown - self._previous_drawdown:.1f}% in one period"
                ),
            ),
            (
                self._consecutive_losses >= self._max_consecutive_losses,
                OverrideTrigger.CONSECUTIVE_LOSSES_EXCEEDED,
                f"Consecutive losses: {self._consecutive_losses} >= {self._max_consecutive_losses}",
            ),
            (
                risk_of_ruin_pct >= self._risk_of_ruin_threshold,
                OverrideTrigger.RISK_OF_RUIN_SURGE,
                f"Risk of ruin: {risk_of_ruin_pct:.1f}% >= {self._risk_of_ruin_threshold}%",
            ),
            (
                system_health < 30,
                OverrideTrigger.SYSTEM_INSTABILITY,
                f"System health: {system_health} < 30",
            ),
            (
                self._compute_daily_pnl() <= -self._max_daily_loss_pct,
                OverrideTrigger.DAILY_LOSS_LIMIT,
                f"Daily loss: {self._compute_daily_pnl():.1f}% <= -{self._max_daily_loss_pct}%",
            ),
        ]

        self._previous_drawdown = current_drawdown

        for triggered, trigger, reason in triggers:
            if triggered:
                return self._activate(trigger, reason)

        return self._state

    def _activate(self, trigger: OverrideTrigger, reason: str) -> SafetyOverrideState:
        now = time.time()
        self._state = SafetyOverrideState(
            is_active=True,
            triggered_by=trigger,
            reason=reason,
            activated_at=now,
            auto_resolve_at=now + self._state.auto_resolve_after,
        )
        self._history.append({
            "trigger": trigger.value,
            "reason": reason,
            "timestamp": now,
        })
        logger.warning("Safety override ACTIVATED: %s — %s", trigger.value, reason)
        return self._state

    def resolve(self, reason: str = "Manual resolution") -> SafetyOverrideState:
        if self._state.is_active:
            self._state.resolved = True
            self._state.resolved_at = time.time()
            self._state.is_active = False
            logger.info("Safety override resolved: %s", reason)
        return self._state

    def manual_override(self, reason: str = "Manual override by operator") -> SafetyOverrideState:
        return self._activate(OverrideTrigger.MANUAL_OVERRIDE, reason)

    def get_state(self) -> SafetyOverrideState:
        return self._state

    def _compute_daily_pnl(self) -> float:
        if not self._daily_pnl:
            return 0.0
        return sum(self._daily_pnl)

    def get_history(self) -> list[dict[str, Any]]:
        return list(self._history)

    def update_thresholds(
        self,
        max_daily_loss: float | None = None,
        max_consecutive_losses: int | None = None,
        risk_of_ruin_threshold: float | None = None,
        drawdown_spike_threshold: float | None = None,
    ) -> None:
        if max_daily_loss is not None:
            self._max_daily_loss_pct = max_daily_loss
        if max_consecutive_losses is not None:
            self._max_consecutive_losses = max_consecutive_losses
        if risk_of_ruin_threshold is not None:
            self._risk_of_ruin_threshold = risk_of_ruin_threshold
        if drawdown_spike_threshold is not None:
            self._drawdown_spike_threshold = drawdown_spike_threshold

    def reset(self) -> None:
        self._state = SafetyOverrideState(is_active=False)
        self._consecutive_losses = 0
        self._daily_pnl.clear()
        self._history.clear()
        logger.info("CapitalSafetyOverrideSystem reset")
