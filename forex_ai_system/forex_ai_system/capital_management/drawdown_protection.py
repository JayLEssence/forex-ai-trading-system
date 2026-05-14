from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class ProtectionAction(StrEnum):
    NORMAL = "NORMAL"
    REDUCE_25 = "REDUCE_25"
    REDUCE_50 = "REDUCE_50"
    REDUCE_75 = "REDUCE_75"
    REDUCE_100 = "REDUCE_100"
    SAFE_MODE = "SAFE_MODE"
    EMERGENCY_HALT = "EMERGENCY_HALT"


@dataclass
class DrawdownLimitSet:
    max_daily_drawdown_pct: float = 5.0
    max_weekly_drawdown_pct: float = 10.0
    max_total_drawdown_pct: float = 15.0
    daily_warning_pct: float = 3.0
    weekly_warning_pct: float = 7.0


@dataclass
class DrawdownProtectionResult:
    action: ProtectionAction
    risk_reduction_pct: float
    current_daily_dd: float
    current_weekly_dd: float
    current_total_dd: float
    limits_breached: list[str]
    recommendation: str
    cooldown_remaining: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.value,
            "risk_reduction_pct": self.risk_reduction_pct,
            "current_daily_dd": round(self.current_daily_dd, 4),
            "current_weekly_dd": round(self.current_weekly_dd, 4),
            "current_total_dd": round(self.current_total_dd, 4),
            "limits_breached": self.limits_breached,
            "recommendation": self.recommendation,
            "cooldown_remaining": round(self.cooldown_remaining, 1),
        }


class DrawdownProtectionSystem:
    def __init__(self, limits: DrawdownLimitSet | None = None):
        self._limits = limits or DrawdownLimitSet()
        self._daily_pnl: list[tuple[float, float]] = []
        self._weekly_pnl: list[tuple[float, float]] = []
        self._peak_balance: float = 0.0
        self._initial_balance: float = 0.0
        self._cooldown_until: float = 0.0
        self._cooldown_duration: float = 3600.0
        self._history: list[dict[str, Any]] = []

    def set_initial_balance(self, balance: float) -> None:
        self._initial_balance = balance
        if balance > self._peak_balance:
            self._peak_balance = balance

    def record_trade(self, pnl_pct: float, balance: float) -> None:
        now = time.time()
        self._daily_pnl.append((now, pnl_pct))
        self._weekly_pnl.append((now, pnl_pct))
        self._clean_old_entries()
        if balance > self._peak_balance:
            self._peak_balance = balance
        if self._initial_balance == 0:
            self._initial_balance = balance

    def _clean_old_entries(self) -> None:
        now = time.time()
        day_ago = now - 86400
        week_ago = now - 604800
        self._daily_pnl = [(t, p) for t, p in self._daily_pnl if t > day_ago]
        self._weekly_pnl = [(t, p) for t, p in self._weekly_pnl if t > week_ago]

    def evaluate(self, current_balance: float | None = None) -> DrawdownProtectionResult:
        limits_breached: list[str] = []
        now = time.time()

        if now < self._cooldown_until:
            remaining = self._cooldown_until - now
            return DrawdownProtectionResult(
                action=ProtectionAction.REDUCE_50,
                risk_reduction_pct=50.0,
                current_daily_dd=self._compute_daily_dd(),
                current_weekly_dd=self._compute_weekly_dd(),
                current_total_dd=self._compute_total_dd(current_balance),
                limits_breached=["Cooldown active from previous breach"],
                recommendation=f"Cooldown active, {remaining:.0f}s remaining",
                cooldown_remaining=remaining,
            )

        daily_dd = self._compute_daily_dd()
        weekly_dd = self._compute_weekly_dd()
        total_dd = self._compute_total_dd(current_balance)

        if total_dd >= self._limits.max_total_drawdown_pct:
            limits_breached.append(
                f"TOTAL_DRAWDOWN: {total_dd:.1f}% >= {self._limits.max_total_drawdown_pct}%")
            self._activate_cooldown()
            return DrawdownProtectionResult(
                action=ProtectionAction.EMERGENCY_HALT,
                risk_reduction_pct=100.0,
                current_daily_dd=daily_dd,
                current_weekly_dd=weekly_dd,
                current_total_dd=total_dd,
                limits_breached=limits_breached,
                recommendation="EMERGENCY: Total drawdown limit breached. Halt all trading.",
            )

        if weekly_dd >= self._limits.max_weekly_drawdown_pct:
            limits_breached.append(
                f"WEEKLY_DRAWDOWN: {weekly_dd:.1f}% >= {self._limits.max_weekly_drawdown_pct}%")
            self._activate_cooldown()
            return DrawdownProtectionResult(
                action=ProtectionAction.SAFE_MODE,
                risk_reduction_pct=75.0,
                current_daily_dd=daily_dd,
                current_weekly_dd=weekly_dd,
                current_total_dd=total_dd,
                limits_breached=limits_breached,
                recommendation=(
                    "SAFE MODE: Weekly drawdown limit breached."
                    " Reduce to safe strategy."
                ),
            )

        if daily_dd >= self._limits.max_daily_drawdown_pct:
            limits_breached.append(
                f"DAILY_DRAWDOWN: {daily_dd:.1f}% >= {self._limits.max_daily_drawdown_pct}%")
            self._activate_cooldown()
            return DrawdownProtectionResult(
                action=ProtectionAction.REDUCE_75,
                risk_reduction_pct=75.0,
                current_daily_dd=daily_dd,
                current_weekly_dd=weekly_dd,
                current_total_dd=total_dd,
                limits_breached=limits_breached,
                recommendation="Daily drawdown limit breached. Reduce risk by 75%.",
            )

        if daily_dd >= self._limits.daily_warning_pct:
            return DrawdownProtectionResult(
                action=ProtectionAction.REDUCE_50,
                risk_reduction_pct=50.0,
                current_daily_dd=daily_dd,
                current_weekly_dd=weekly_dd,
                current_total_dd=total_dd,
                limits_breached=[],
                recommendation=f"Daily drawdown warning: {daily_dd:.1f}%. Reduce risk by 50%.",
            )

        if weekly_dd >= self._limits.weekly_warning_pct:
            return DrawdownProtectionResult(
                action=ProtectionAction.REDUCE_25,
                risk_reduction_pct=25.0,
                current_daily_dd=daily_dd,
                current_weekly_dd=weekly_dd,
                current_total_dd=total_dd,
                limits_breached=[],
                recommendation=f"Weekly drawdown warning: {weekly_dd:.1f}%. Reduce risk by 25%.",
            )

        return DrawdownProtectionResult(
            action=ProtectionAction.NORMAL,
            risk_reduction_pct=0.0,
            current_daily_dd=daily_dd,
            current_weekly_dd=weekly_dd,
            current_total_dd=total_dd,
            limits_breached=[],
            recommendation="Normal operations. No drawdown limits breached.",
        )

    def _compute_daily_dd(self) -> float:
        if not self._daily_pnl:
            return 0.0
        total_pnl = sum(p for _, p in self._daily_pnl)
        return abs(total_pnl) * 100.0 if total_pnl < 0 else 0.0

    def _compute_weekly_dd(self) -> float:
        if not self._weekly_pnl:
            return 0.0
        total_pnl = sum(p for _, p in self._weekly_pnl)
        return abs(total_pnl) * 100.0 if total_pnl < 0 else 0.0

    def _compute_total_dd(self, current_balance: float | None) -> float:
        if current_balance is not None and self._peak_balance > 0:
            dd = (self._peak_balance - current_balance) / self._peak_balance * 100.0
            return max(0.0, dd)
        return 0.0

    def _activate_cooldown(self) -> None:
        self._cooldown_until = time.time() + self._cooldown_duration
        logger.warning("Drawdown protection cooldown activated for %.0fs", self._cooldown_duration)

    def reset_cooldown(self) -> None:
        self._cooldown_until = 0.0

    def reset_daily(self) -> None:
        self._daily_pnl = [
            (t, p) for t, p in self._daily_pnl
            if t > time.time() - 86400
        ]

    def update_limits(self, **kwargs: Any) -> None:
        for key, value in kwargs.items():
            if hasattr(self._limits, key):
                setattr(self._limits, key, value)

    def reset(self) -> None:
        self._daily_pnl.clear()
        self._weekly_pnl.clear()
        self._peak_balance = 0.0
        self._cooldown_until = 0.0
        logger.info("DrawdownProtectionSystem reset")
