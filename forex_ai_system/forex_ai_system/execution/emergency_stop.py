from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from loguru import logger


class EmergencyStopReason(StrEnum):
    MANUAL = "manual"
    DRAWDOWN_BREACH = "drawdown_breach"
    SYSTEM_HEALTH_CRITICAL = "system_health_critical"
    VOLATILITY_SPIKE = "volatility_spike"
    BROKER_DISCONNECT = "broker_disconnect"
    RISK_ENGINE_FAILURE = "risk_engine_failure"
    CONSECUTIVE_LOSSES = "consecutive_losses"
    DATA_CORRUPTION = "data_corruption"
    UNKNOWN = "unknown"


@dataclass
class EmergencyStopState:
    engaged: bool = False
    reason: EmergencyStopReason = EmergencyStopReason.UNKNOWN
    triggered_at: datetime | None = None
    triggered_by: str = ""
    details: str = ""
    positions_closed: int = 0
    positions_failed: int = 0
    resolved_at: datetime | None = None
    resolved_by: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "engaged": self.engaged,
            "reason": self.reason.value,
            "triggered_at": self.triggered_at.isoformat() if self.triggered_at else None,
            "triggered_by": self.triggered_by,
            "details": self.details,
            "positions_closed": self.positions_closed,
            "positions_failed": self.positions_failed,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "resolved_by": self.resolved_by,
        }


@dataclass
class EmergencyStopEvent:
    timestamp: datetime
    action: str
    reason: EmergencyStopReason
    details: str
    success: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "action": self.action,
            "reason": self.reason.value,
            "details": self.details,
            "success": self.success,
        }


class EmergencyStopSystem:
    def __init__(self, broker: Any | None = None):
        self._broker = broker
        self._state = EmergencyStopState()
        self._history: list[EmergencyStopEvent] = []

    @property
    def state(self) -> EmergencyStopState:
        return self._state

    @property
    def is_engaged(self) -> bool:
        return self._state.engaged

    @property
    def history(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self._history]

    async def engage(
        self,
        reason: EmergencyStopReason = EmergencyStopReason.UNKNOWN,
        triggered_by: str = "system",
        details: str = "",
    ) -> EmergencyStopState:
        if self._state.engaged:
            logger.warning(f"Emergency stop already engaged ({self._state.reason})")
            return self._state

        logger.critical(
            f"EMERGENCY STOP engaged: reason={reason.value}, by={triggered_by}, details={details}"
        )

        positions_closed = 0
        positions_failed = 0

        if self._broker is not None:
            try:
                results = await self._broker.close_all_positions()
                for r in results:
                    if r.success:
                        positions_closed += 1
                    else:
                        positions_failed += 1
                logger.info(
                    f"Emergency stop closed {positions_closed} positions "
                    f"({positions_failed} failed)"
                )
            except Exception as e:
                logger.error(f"Emergency stop close positions failed: {e}")

        self._state = EmergencyStopState(
            engaged=True,
            reason=reason,
            triggered_at=datetime.now(UTC),
            triggered_by=triggered_by,
            details=details,
            positions_closed=positions_closed,
            positions_failed=positions_failed,
        )

        self._history.append(
            EmergencyStopEvent(
                timestamp=datetime.now(UTC),
                action="engage",
                reason=reason,
                details=f"{details} | closed={positions_closed} failed={positions_failed}",
                success=True,
            )
        )

        return self._state

    async def resolve(
        self,
        resolved_by: str = "system",
    ) -> EmergencyStopState:
        if not self._state.engaged:
            logger.warning("Emergency stop not engaged, cannot resolve")
            return self._state

        logger.info(f"Emergency stop resolved by {resolved_by}")
        self._state.engaged = False
        self._state.resolved_at = datetime.now(UTC)
        self._state.resolved_by = resolved_by

        self._history.append(
            EmergencyStopEvent(
                timestamp=datetime.now(UTC),
                action="resolve",
                reason=self._state.reason,
                details=f"Resolved by {resolved_by}",
                success=True,
            )
        )

        return self._state

    async def check_triggers(
        self,
        *,
        drawdown_pct: float | None = None,
        system_health_score: int | None = None,
        volatility: float | None = None,
        broker_connected: bool | None = None,
        consecutive_losses: int | None = None,
    ) -> EmergencyStopReason | None:
        triggers: list[tuple[EmergencyStopReason, bool]] = []

        if drawdown_pct is not None:
            triggers.append(
                (EmergencyStopReason.DRAWDOWN_BREACH, drawdown_pct > 25.0)
            )
        if system_health_score is not None:
            triggers.append(
                (EmergencyStopReason.SYSTEM_HEALTH_CRITICAL, system_health_score < 30)
            )
        if volatility is not None:
            triggers.append(
                (EmergencyStopReason.VOLATILITY_SPIKE, volatility > 0.005)
            )
        if broker_connected is not None:
            triggers.append(
                (EmergencyStopReason.BROKER_DISCONNECT, not broker_connected)
            )
        if consecutive_losses is not None:
            triggers.append(
                (EmergencyStopReason.CONSECUTIVE_LOSSES, consecutive_losses > 7)
            )

        for reason, triggered in triggers:
            if triggered:
                return reason

        return None

    def get_dashboard_data(self) -> dict[str, Any]:
        return {
            "state": self._state.to_dict(),
            "recent_events": self._history[-5:],
            "total_engagements": len(self._history),
        }
