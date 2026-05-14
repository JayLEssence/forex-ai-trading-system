from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from loguru import logger

GATE_CHECK_NAMES = [
    "risk_engine_approved",
    "system_health_ok",
    "spread_acceptable",
    "slippage_acceptable",
    "volatility_normal",
    "market_session_allowed",
    "drawdown_limit_ok",
    "consecutive_losses_ok",
    "broker_connected",
    "capital_protection_ok",
]


@dataclass
class SafetyCheckResult:
    passed: bool
    check_name: str
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "check_name": self.check_name,
            "reason": self.reason,
            "details": self.details,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class SafetyGateConfig:
    max_spread_pct: float = 0.0005
    max_slippage_pct: float = 0.001
    max_drawdown_pct: float = 20.0
    max_consecutive_losses: int = 5
    min_system_health: int = 50
    volatility_spike_threshold: float = 0.003
    max_open_positions: int = 10
    max_risk_per_trade_pct: float = 1.0
    max_daily_risk_pct: float = 10.0
    capital_protection_enabled: bool = True


class ExecutionSafetyGate:
    def __init__(self, config: SafetyGateConfig | None = None):
        self._config = config or SafetyGateConfig()
        self._history: list[SafetyCheckResult] = []

    @property
    def config(self) -> SafetyGateConfig:
        return self._config

    @property
    def history(self) -> list[dict[str, Any]]:
        return [h.to_dict() for h in self._history[-100:]]

    async def validate(
        self,
        *,
        symbol: str,
        direction: str,
        volume: float,
        spread: float | None = None,
        slippage: float | None = None,
        volatility: float | None = None,
        session: str | None = None,
        current_drawdown_pct: float | None = None,
        consecutive_losses: int = 0,
        system_health_score: int = 100,
        broker_connected: bool = True,
        open_positions: int = 0,
        daily_risk_used_pct: float = 0.0,
        risk_engine_approved: bool = True,
        risk_engine_reason: str = "",
    ) -> tuple[bool, list[SafetyCheckResult]]:
        results: list[SafetyCheckResult] = []

        checks = [
            self._check_risk_engine(risk_engine_approved, risk_engine_reason),
            self._check_system_health(system_health_score),
            self._check_spread(spread),
            self._check_slippage(slippage),
            self._check_volatility(volatility),
            self._check_session(session),
            self._check_drawdown(current_drawdown_pct),
            self._check_consecutive_losses(consecutive_losses),
            self._check_broker(broker_connected),
            self._check_capital_protection(
                open_positions, daily_risk_used_pct, volume
            ),
        ]

        for check in checks:
            results.append(check)
            self._history.append(check)

        all_passed = all(r.passed for r in results)
        if not all_passed:
            failed = [r for r in results if not r.passed]
            logger.warning(
                f"Safety gate BLOCKED {direction} {symbol}: "
                f"{len(failed)}/{len(results)} checks failed"
            )

        return all_passed, results

    async def validate_all(
        self,
        context: dict[str, Any],
    ) -> tuple[bool, list[SafetyCheckResult]]:
        return await self.validate(
            symbol=context.get("symbol", ""),
            direction=context.get("direction", ""),
            volume=context.get("volume", 0.0),
            spread=context.get("spread"),
            slippage=context.get("slippage"),
            volatility=context.get("volatility"),
            session=context.get("session"),
            current_drawdown_pct=context.get("current_drawdown_pct"),
            consecutive_losses=context.get("consecutive_losses", 0),
            system_health_score=context.get("system_health_score", 100),
            broker_connected=context.get("broker_connected", True),
            open_positions=context.get("open_positions", 0),
            daily_risk_used_pct=context.get("daily_risk_used_pct", 0.0),
            risk_engine_approved=context.get("risk_engine_approved", True),
            risk_engine_reason=context.get("risk_engine_reason", ""),
        )

    def _check_risk_engine(
        self, approved: bool, reason: str
    ) -> SafetyCheckResult:
        return SafetyCheckResult(
            passed=approved,
            check_name="risk_engine_approved",
            reason=reason or "Risk engine approval required",
            details={"approved": approved},
        )

    def _check_system_health(self, score: int) -> SafetyCheckResult:
        passed = score >= self._config.min_system_health
        return SafetyCheckResult(
            passed=passed,
            check_name="system_health_ok",
            reason=(
                f"System health {score} >= {self._config.min_system_health}"
                if passed
                else f"System health {score} < {self._config.min_system_health}"
            ),
            details={"score": score, "min_score": self._config.min_system_health},
        )

    def _check_spread(self, spread: float | None) -> SafetyCheckResult:
        if spread is None:
            return SafetyCheckResult(
                passed=True,
                check_name="spread_acceptable",
                reason="Spread not provided, skipping check",
            )
        passed = spread <= self._config.max_spread_pct
        return SafetyCheckResult(
            passed=passed,
            check_name="spread_acceptable",
            reason=(
                f"Spread {spread:.5f} within limit {self._config.max_spread_pct:.5f}"
                if passed
                else f"Spread {spread:.5f} exceeds limit {self._config.max_spread_pct:.5f}"
            ),
            details={"spread": spread, "max_spread": self._config.max_spread_pct},
        )

    def _check_slippage(self, slippage: float | None) -> SafetyCheckResult:
        if slippage is None:
            return SafetyCheckResult(
                passed=True,
                check_name="slippage_acceptable",
                reason="Slippage not provided, skipping check",
            )
        passed = slippage <= self._config.max_slippage_pct
        return SafetyCheckResult(
            passed=passed,
            check_name="slippage_acceptable",
            reason=(
                f"Slippage {slippage:.5f} within limit"
                if passed
                else f"Slippage {slippage:.5f} exceeds limit"
            ),
            details={
                "slippage": slippage,
                "max_slippage": self._config.max_slippage_pct,
            },
        )

    def _check_volatility(self, volatility: float | None) -> SafetyCheckResult:
        if volatility is None:
            return SafetyCheckResult(
                passed=True,
                check_name="volatility_normal",
                reason="Volatility not provided, skipping check",
            )
        passed = volatility <= self._config.volatility_spike_threshold
        return SafetyCheckResult(
            passed=passed,
            check_name="volatility_normal",
            reason=(
                f"Volatility {volatility:.5f} within threshold"
                if passed
                else (
                    f"Volatility spike: {volatility:.5f} > "
                    f"{self._config.volatility_spike_threshold:.5f}"
                )
            ),
            details={
                "volatility": volatility,
                "threshold": self._config.volatility_spike_threshold,
            },
        )

    def _check_session(self, session: str | None) -> SafetyCheckResult:
        if session is None:
            return SafetyCheckResult(
                passed=True,
                check_name="market_session_allowed",
                reason="Session not provided, skipping check",
            )
        allowed_sessions = {"london", "new_york", "asia", "sydney"}
        passed = session.lower() in allowed_sessions
        return SafetyCheckResult(
            passed=passed,
            check_name="market_session_allowed",
            reason=(
                f"Session {session} allowed"
                if passed
                else f"Session {session} not in allowed sessions"
            ),
            details={"session": session, "allowed_sessions": list(allowed_sessions)},
        )

    def _check_drawdown(self, drawdown: float | None) -> SafetyCheckResult:
        if drawdown is None:
            return SafetyCheckResult(
                passed=True,
                check_name="drawdown_limit_ok",
                reason="Drawdown not provided, skipping check",
            )
        passed = drawdown <= self._config.max_drawdown_pct
        return SafetyCheckResult(
            passed=passed,
            check_name="drawdown_limit_ok",
            reason=(
                f"Drawdown {drawdown:.1f}% within limit {self._config.max_drawdown_pct}%"
                if passed
                else f"Drawdown {drawdown:.1f}% exceeds limit {self._config.max_drawdown_pct}%"
            ),
            details={
                "drawdown_pct": drawdown,
                "max_drawdown_pct": self._config.max_drawdown_pct,
            },
        )

    def _check_consecutive_losses(self, count: int) -> SafetyCheckResult:
        passed = count < self._config.max_consecutive_losses
        return SafetyCheckResult(
            passed=passed,
            check_name="consecutive_losses_ok",
            reason=(
                f"Consecutive losses {count} < {self._config.max_consecutive_losses}"
                if passed
                else f"Consecutive losses {count} >= {self._config.max_consecutive_losses}"
            ),
            details={
                "consecutive_losses": count,
                "max_consecutive_losses": self._config.max_consecutive_losses,
            },
        )

    def _check_broker(self, connected: bool) -> SafetyCheckResult:
        return SafetyCheckResult(
            passed=connected,
            check_name="broker_connected",
            reason="Broker connected" if connected else "Broker not connected",
            details={"connected": connected},
        )

    def _check_capital_protection(
        self,
        open_positions: int,
        daily_risk_used_pct: float,
        volume: float,
    ) -> SafetyCheckResult:
        if not self._config.capital_protection_enabled:
            return SafetyCheckResult(
                passed=True,
                check_name="capital_protection_ok",
                reason="Capital protection disabled",
            )
        pos_ok = open_positions < self._config.max_open_positions
        daily_ok = daily_risk_used_pct < self._config.max_daily_risk_pct
        passed = pos_ok and daily_ok

        reasons: list[str] = []
        if not pos_ok:
            reasons.append(
                f"Open positions {open_positions} >= {self._config.max_open_positions}"
            )
        if not daily_ok:
            reasons.append(
                f"Daily risk {daily_risk_used_pct:.1f}% >= {self._config.max_daily_risk_pct}%"
            )

        return SafetyCheckResult(
            passed=passed,
            check_name="capital_protection_ok",
            reason="; ".join(reasons) if reasons else "Capital protection OK",
            details={
                "open_positions": open_positions,
                "max_open_positions": self._config.max_open_positions,
                "daily_risk_used_pct": daily_risk_used_pct,
                "max_daily_risk_pct": self._config.max_daily_risk_pct,
            },
        )
