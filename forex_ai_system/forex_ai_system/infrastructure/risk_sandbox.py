from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class SandboxConfig:
    max_exposure_pct: float = 5.0
    max_drawdown_pct: float = 15.0
    max_daily_losses: int = 3
    max_consecutive_losses: int = 5
    max_open_positions: int = 3
    max_correlation_pct: float = 0.70
    enabled: bool = True
    auto_lock_on_breach: bool = True
    lock_duration_seconds: float = 3600.0


@dataclass
class StrategyExposure:
    strategy_name: str
    current_exposure_pct: float = 0.0
    current_drawdown_pct: float = 0.0
    daily_losses: int = 0
    consecutive_losses: int = 0
    open_positions: int = 0
    total_pnl: float = 0.0
    locked: bool = False
    locked_until: float = 0.0
    breach_history: list[dict[str, Any]] = field(default_factory=list)
    correlation_with_others: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy_name": self.strategy_name,
            "current_exposure_pct": self.current_exposure_pct,
            "current_drawdown_pct": self.current_drawdown_pct,
            "daily_losses": self.daily_losses,
            "consecutive_losses": self.consecutive_losses,
            "open_positions": self.open_positions,
            "total_pnl": self.total_pnl,
            "locked": self.locked,
            "locked_until": self.locked_until,
            "breach_count": len(self.breach_history),
        }


class RiskSandbox:
    def __init__(self, strategy_name: str, config: SandboxConfig | None = None):
        self._strategy_name = strategy_name
        self._config = config or SandboxConfig()
        self._exposure = StrategyExposure(strategy_name=strategy_name)

    @property
    def strategy_name(self) -> str:
        return self._strategy_name

    @property
    def is_locked(self) -> bool:
        if not self._exposure.locked:
            return False
        if time.time() >= self._exposure.locked_until:
            self._exposure.locked = False
            return False
        return True

    def check_trade_allowed(
        self,
        proposed_exposure_pct: float,
        correlation_matrix: dict[str, float] | None = None,
    ) -> tuple[bool, str]:
        if not self._config.enabled:
            return True, "Sandbox disabled"

        if self.is_locked:
            remaining = int(self._exposure.locked_until - time.time())
            return False, f"Strategy locked for {remaining}s (breach cooldown)"

        checks: list[tuple[bool, str]] = [
            (
                self._exposure.current_exposure_pct + proposed_exposure_pct
                <= self._config.max_exposure_pct,
                f"Exposure {self._exposure.current_exposure_pct + proposed_exposure_pct:.1f}% exceeds max {self._config.max_exposure_pct}%",  # noqa: E501
            ),
            (
                self._exposure.current_drawdown_pct <= self._config.max_drawdown_pct,
                f"Drawdown {self._exposure.current_drawdown_pct:.1f}% exceeds max {self._config.max_drawdown_pct}%",  # noqa: E501
            ),
            (
                self._exposure.daily_losses < self._config.max_daily_losses,
                f"Daily losses {self._exposure.daily_losses} >= max {self._config.max_daily_losses}",  # noqa: E501
            ),
            (
                self._exposure.consecutive_losses < self._config.max_consecutive_losses,
                f"Consecutive losses {self._exposure.consecutive_losses} >= max {self._config.max_consecutive_losses}",  # noqa: E501
            ),
            (
                self._exposure.open_positions < self._config.max_open_positions,
                f"Open positions {self._exposure.open_positions} >= max {self._config.max_open_positions}",  # noqa: E501
            ),
        ]

        if correlation_matrix:
            for other_strategy, corr in correlation_matrix.items():
                if (
                    other_strategy != self._strategy_name
                    and corr > self._config.max_correlation_pct
                ):
                    checks.append(
                        (
                            False,
                            f"Correlation with {other_strategy}: {corr:.2f} > max {self._config.max_correlation_pct}",  # noqa: E501
                        )
                    )

        for passed, message in checks:
            if not passed:
                if self._config.auto_lock_on_breach:
                    self._lock()
                return False, message

        return True, "Trade allowed"

    def record_trade_open(self, exposure_pct: float) -> None:
        self._exposure.current_exposure_pct += exposure_pct
        self._exposure.open_positions += 1

    def record_trade_close(self, pnl_pct: float, exposure_pct: float) -> None:
        self._exposure.current_exposure_pct = max(
            0, self._exposure.current_exposure_pct - exposure_pct
        )
        self._exposure.open_positions = max(0, self._exposure.open_positions - 1)
        self._exposure.total_pnl += pnl_pct

        if pnl_pct < 0:
            self._exposure.consecutive_losses += 1
            self._exposure.daily_losses += 1
            self._exposure.current_drawdown_pct += abs(pnl_pct)
        else:
            self._exposure.consecutive_losses = 0
            self._exposure.current_drawdown_pct = max(
                0, self._exposure.current_drawdown_pct - pnl_pct * 0.5
            )

    def reset_daily_counters(self) -> None:
        self._exposure.daily_losses = 0

    def reset_drawdown(self) -> None:
        self._exposure.current_drawdown_pct = 0.0

    def get_exposure(self) -> StrategyExposure:
        return self._exposure

    def get_config(self) -> SandboxConfig:
        return self._config

    def update_config(self, config: SandboxConfig) -> None:
        self._config = config

    def _lock(self) -> None:
        self._exposure.locked = True
        self._exposure.locked_until = time.time() + self._config.lock_duration_seconds
        self._exposure.breach_history.append(
            {
                "timestamp": time.time(),
                "reason": "Auto-lock on breach",
                "exposure": self._exposure.current_exposure_pct,
                "drawdown": self._exposure.current_drawdown_pct,
            }
        )
        logger.warning(
            "RiskSandbox %s locked for %.1fs",
            self._strategy_name,
            self._config.lock_duration_seconds,
        )

    def unlock(self) -> None:
        self._exposure.locked = False
        self._exposure.locked_until = 0.0
        logger.info("RiskSandbox %s manually unlocked", self._strategy_name)


class RiskSandboxManager:
    def __init__(self):
        self._sandboxes: dict[str, RiskSandbox] = {}
        self._global_max_exposure_pct: float = 30.0
        self._global_max_drawdown_pct: float = 25.0
        self._lock = asyncio.Lock()

    def register_strategy(
        self, strategy_name: str, config: SandboxConfig | None = None
    ) -> RiskSandbox:
        if strategy_name in self._sandboxes:
            return self._sandboxes[strategy_name]
        sandbox = RiskSandbox(strategy_name, config)
        self._sandboxes[strategy_name] = sandbox
        logger.info("Registered risk sandbox for strategy: %s", strategy_name)
        return sandbox

    def get_sandbox(self, strategy_name: str) -> RiskSandbox | None:
        return self._sandboxes.get(strategy_name)

    def get_all_sandboxes(self) -> dict[str, RiskSandbox]:
        return dict(self._sandboxes)

    async def check_global_allowed(
        self,
        proposed_total_exposure_pct: float,
        correlation_matrix: dict[str, dict[str, float]] | None = None,
    ) -> tuple[bool, str]:
        async with self._lock:
            total_exposure = sum(
                s.get_exposure().current_exposure_pct for s in self._sandboxes.values()
            )

            if total_exposure + proposed_total_exposure_pct > self._global_max_exposure_pct:
                return (
                    False,
                    f"Global exposure {total_exposure + proposed_total_exposure_pct:.1f}% exceeds cap {self._global_max_exposure_pct}%",  # noqa: E501
                )

            max_strategy_drawdown = max(
                (s.get_exposure().current_drawdown_pct for s in self._sandboxes.values()),
                default=0.0,
            )
            if max_strategy_drawdown > self._global_max_drawdown_pct:
                return (
                    False,
                    f"Global drawdown {max_strategy_drawdown:.1f}% exceeds cap {self._global_max_drawdown_pct}%",  # noqa: E501
                )

            if correlation_matrix:
                for strat_a, correlations in correlation_matrix.items():
                    for strat_b, corr in correlations.items():
                        if strat_a != strat_b and corr > 0.80:
                            return False, f"Correlation risk: {strat_a} <-> {strat_b} = {corr:.2f}"

            return True, "Global checks passed"

    def get_global_exposure_summary(self) -> dict[str, Any]:
        total_exposure = sum(
            s.get_exposure().current_exposure_pct for s in self._sandboxes.values()
        )
        locked_count = sum(1 for s in self._sandboxes.values() if s.is_locked)
        return {
            "total_strategies": len(self._sandboxes),
            "total_exposure_pct": round(total_exposure, 2),
            "global_max_exposure_pct": self._global_max_exposure_pct,
            "global_max_drawdown_pct": self._global_max_drawdown_pct,
            "locked_strategies": locked_count,
            "risk_remaining_pct": round(max(0, self._global_max_exposure_pct - total_exposure), 2),
        }

    def update_global_limits(
        self, max_exposure: float | None = None, max_drawdown: float | None = None
    ) -> None:
        if max_exposure is not None:
            self._global_max_exposure_pct = max_exposure
        if max_drawdown is not None:
            self._global_max_drawdown_pct = max_drawdown
        logger.info("Global limits updated: exposure=%s, drawdown=%s", max_exposure, max_drawdown)

    def reset_all_daily_counters(self) -> None:
        for sandbox in self._sandboxes.values():
            sandbox.reset_daily_counters()
        logger.info("Daily counters reset for all %d sandboxes", len(self._sandboxes))
