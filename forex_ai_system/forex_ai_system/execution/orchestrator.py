from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings
from forex_ai_system.execution.audit_logger import AuditLogger
from forex_ai_system.execution.broker_interface import (
    OrderDirection,
    OrderRequest,
    OrderResult,
    OrderType,
)
from forex_ai_system.execution.emergency_stop import (
    EmergencyStopReason,
    EmergencyStopSystem,
)
from forex_ai_system.execution.failover import BrokerFailoverSystem
from forex_ai_system.execution.latency_monitor import LatencyMonitor
from forex_ai_system.execution.position_sizing import (
    PositionSizingEngine,
)
from forex_ai_system.execution.safety_gate import (
    ExecutionSafetyGate,
)

settings = get_settings()


class ExecutionMode(StrEnum):
    PAPER_TRADING = "paper_trading"
    LIVE_TRADING = "live_trading"
    EMERGENCY_STOP = "emergency_stop"


@dataclass
class OrchestratorState:
    mode: ExecutionMode = ExecutionMode.PAPER_TRADING
    orders_executed: int = 0
    orders_failed: int = 0
    total_volume: float = 0.0
    last_execution: datetime | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    manual_confirmation_token: str = ""
    mode_locked: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "orders_executed": self.orders_executed,
            "orders_failed": self.orders_failed,
            "total_volume": self.total_volume,
            "last_execution": self.last_execution.isoformat() if self.last_execution else None,
            "started_at": self.started_at.isoformat(),
            "mode_locked": self.mode_locked,
        }


class LiveTradingOrchestrator:
    def __init__(
        self,
        failover_system: BrokerFailoverSystem,
        safety_gate: ExecutionSafetyGate | None = None,
        position_sizing: PositionSizingEngine | None = None,
        audit_logger: AuditLogger | None = None,
        latency_monitor: LatencyMonitor | None = None,
        emergency_stop: EmergencyStopSystem | None = None,
        min_health_for_live: int = 85,
    ):
        self._failover = failover_system
        self._safety_gate = safety_gate or ExecutionSafetyGate()
        self._sizing = position_sizing or PositionSizingEngine()
        self._audit = audit_logger or AuditLogger()
        self._latency = latency_monitor or LatencyMonitor()
        self._emergency = emergency_stop or EmergencyStopSystem(
            broker=failover_system.current_adapter
        )
        self._min_health_for_live = min_health_for_live
        self._state = OrchestratorState()
        self._risk_manager: Any = None
        self._system_health_score: int = 100
        self._daily_risk_used_pct: float = 0.0
        self._consecutive_losses: int = 0
        self._current_drawdown_pct: float = 0.0

        if settings.demo_mode or not settings.allow_trading:
            self._state.mode = ExecutionMode.PAPER_TRADING
            self._state.mode_locked = True
        else:
            self._state.mode = ExecutionMode.PAPER_TRADING

        if not settings.allow_trading:
            logger.info("Trading disabled by configuration. PAPER_TRADING forced.")

    @property
    def state(self) -> OrchestratorState:
        return self._state

    @property
    def audit_logger(self) -> AuditLogger:
        return self._audit

    @property
    def latency_monitor(self) -> LatencyMonitor:
        return self._latency

    @property
    def safety_gate(self) -> ExecutionSafetyGate:
        return self._safety_gate

    @property
    def emergency_stop(self) -> EmergencyStopSystem:
        return self._emergency

    @property
    def failover_system(self) -> BrokerFailoverSystem:
        return self._failover

    def set_risk_context(
        self,
        drawdown_pct: float = 0.0,
        consecutive_losses: int = 0,
        daily_risk_used_pct: float = 0.0,
        system_health_score: int = 100,
    ) -> None:
        self._current_drawdown_pct = drawdown_pct
        self._consecutive_losses = consecutive_losses
        self._daily_risk_used_pct = daily_risk_used_pct
        self._system_health_score = system_health_score

    async def execute_trade(
        self,
        *,
        symbol: str,
        direction: str,
        strategy_source: str = "unknown",
        confidence: float = 0.5,
        edge_score: int = 50,
        account_balance: float = 10000.0,
        atr: float | None = None,
        spread: float | None = None,
        volatility: float | None = None,
        session: str | None = None,
        risk_multiplier: float = 1.0,
        market_regime: str = "unknown",
    ) -> dict[str, Any]:
        if self._state.mode == ExecutionMode.EMERGENCY_STOP:
            logger.warning(f"Trade blocked: emergency stop engaged for {symbol}")
            return {
                "success": False,
                "error": "emergency_stop",
                "message": "Emergency stop is engaged. All trading halted.",
            }

        trigger = await self._emergency.check_triggers(
            drawdown_pct=self._current_drawdown_pct,
            system_health_score=self._system_health_score,
            volatility=volatility,
            consecutive_losses=self._consecutive_losses,
        )
        if trigger is not None:
            await self._emergency.engage(
                reason=trigger,
                triggered_by="orchestrator",
                details=f"Auto-triggered during pre-trade check for {symbol}",
            )
            return {
                "success": False,
                "error": "emergency_stop",
                "message": f"Emergency stop triggered: {trigger.value}",
            }

        sizing = self._sizing.calculate(
            account_balance=account_balance,
            symbol=symbol,
            atr=atr,
            confidence=confidence,
            edge_score=edge_score,
            risk_multiplier=risk_multiplier,
        )

        broker = self._failover.current_adapter
        order = OrderRequest(
            symbol=symbol,
            direction=OrderDirection(direction.lower()),
            volume=sizing.lot_size,
            order_type=OrderType.MARKET,
            comment=f"AI:{strategy_source}|conf:{confidence:.2f}|edge:{edge_score}",
        )

        volume = order.volume
        safety_passed, safety_results = await self._safety_gate.validate(
            symbol=symbol,
            direction=direction,
            volume=volume,
            spread=spread,
            volatility=volatility,
            session=session,
            current_drawdown_pct=self._current_drawdown_pct,
            consecutive_losses=self._consecutive_losses,
            system_health_score=self._system_health_score,
            broker_connected=broker.is_connected,
            open_positions=0,
            daily_risk_used_pct=self._daily_risk_used_pct,
        )

        if not safety_passed:
            failed_checks = [
                r.check_name for r in safety_results if not r.passed
            ]
            self._audit.log_trade(
                symbol=symbol,
                direction=direction,
                strategy_source=strategy_source,
                lot_size=volume,
                entry_price=None,
                success=False,
                error=f"safety_gate_blocked:{','.join(failed_checks)}",
                broker=broker.name,
                mode=self._state.mode.value,
                confidence_score=confidence,
                edge_score=edge_score,
                risk_checks_passed=False,
                risk_checks_failed=failed_checks,
            )
            self._state.orders_failed += 1
            return {
                "success": False,
                "error": "safety_gate_blocked",
                "safety_results": [r.to_dict() for r in safety_results],
                "message": f"Safety gate blocked: {','.join(failed_checks)}",
            }

        if self._state.mode == ExecutionMode.PAPER_TRADING:
            if hasattr(broker, "_simulate_latency"):
                import asyncio
                await asyncio.sleep(0.05)

            result = OrderResult(
                success=True,
                ticket=hash(f"{symbol}_{datetime.now(UTC)}") % 1000000,
                price=self._get_simulated_price(symbol),
                volume=volume,
                message=f"PAPER: {direction.upper()} {symbol} {volume} lots",
                broker_order_id="paper",
            )
        else:
            result = await self._failover.execute_order(order)

        if result.success:
            self._state.orders_executed += 1
            self._state.total_volume += volume
            self._state.last_execution = datetime.now(UTC)

            self._audit.log_trade(
                symbol=symbol,
                direction=direction,
                strategy_source=strategy_source,
                lot_size=volume,
                entry_price=result.price,
                success=True,
                ticket=result.ticket,
                slippage=result.slippage,
                execution_latency_ms=result.latency_ms,
                broker=broker.name,
                mode=self._state.mode.value,
                confidence_score=confidence,
                edge_score=edge_score,
                risk_checks_passed=True,
                broker_response=result.message,
            )
        else:
            self._state.orders_failed += 1

            self._audit.log_trade(
                symbol=symbol,
                direction=direction,
                strategy_source=strategy_source,
                lot_size=volume,
                entry_price=None,
                success=False,
                error=result.error,
                broker=broker.name,
                mode=self._state.mode.value,
                confidence_score=confidence,
                edge_score=edge_score,
                risk_checks_passed=True,
                broker_response=result.message,
            )

        return {
            "success": result.success,
            "ticket": result.ticket,
            "price": result.price,
            "volume": result.volume,
            "message": result.message,
            "error": result.error,
            "latency_ms": result.latency_ms,
            "slippage": result.slippage,
            "mode": self._state.mode.value,
            "broker": broker.name,
            "sizing": sizing.to_dict(),
            "safety_results": [r.to_dict() for r in safety_results],
        }

    async def close_position(self, ticket: int) -> dict[str, Any]:
        result = await self._failover.close_position_via_failover(ticket)
        if result.success:
            self._audit.log(
                event_type="close",
                symbol="",
                direction="",
                strategy_source="manual",
                lot_size=result.volume or 0.0,
                entry_price=result.price,
                success=True,
                ticket=ticket,
                broker=self._failover.current_adapter.name,
                mode=self._state.mode.value,
            )
        return {
            "success": result.success,
            "ticket": ticket,
            "message": result.message,
            "error": result.error,
        }

    async def get_positions(self) -> list[dict[str, Any]]:
        return await self._failover.current_adapter.get_positions()

    async def get_balance(self) -> float:
        return await self._failover.current_adapter.get_balance()

    async def trigger_emergency_stop(
        self,
        reason: EmergencyStopReason = EmergencyStopReason.MANUAL,
        triggered_by: str = "user",
        details: str = "",
    ) -> dict[str, Any]:
        state = await self._emergency.engage(
            reason=reason, triggered_by=triggered_by, details=details
        )
        self._state.mode = ExecutionMode.EMERGENCY_STOP
        return state.to_dict()

    async def emergency_resolve(self, resolved_by: str = "user") -> dict[str, Any]:
        state = await self._emergency.resolve(resolved_by=resolved_by)
        self._state.mode = (
            ExecutionMode.PAPER_TRADING
            if not settings.allow_trading
            else ExecutionMode.LIVE_TRADING
        )
        return state.to_dict()

    async def set_mode(
        self, mode: ExecutionMode, confirmation_token: str = ""
    ) -> dict[str, Any]:
        if self._state.mode_locked and mode != ExecutionMode.PAPER_TRADING:
            return {
                "success": False,
                "error": "mode_locked",
                "message": (
                    "Mode locked to PAPER_TRADING by config. "
                    "Set ALLOW_TRADING=true to unlock."
                ),
            }

        if mode == ExecutionMode.LIVE_TRADING:
            if not settings.allow_trading:
                return {
                    "success": False,
                    "error": "trading_disabled",
                    "message": "ALLOW_TRADING is false. Cannot enable live trading.",
                }
            if self._system_health_score < self._min_health_for_live:
                return {
                    "success": False,
                    "error": "health_too_low",
                    "message": (
                        f"Health {self._system_health_score} < "
                        f"{self._min_health_for_live} required for live trading."
                    ),
                }

        self._state.mode = mode
        logger.info(f"Execution mode changed to {mode.value}")
        return {
            "success": True,
            "mode": mode.value,
            "message": f"Mode changed to {mode.value}",
        }

    def get_status(self) -> dict[str, Any]:
        return {
            "state": self._state.to_dict(),
            "broker": self._failover.current_adapter.name,
            "broker_connected": self._failover.current_adapter.is_connected,
            "failover": self._failover.get_status(),
            "emergency": self._emergency.state.to_dict(),
            "safety_gate_config": {
                "max_spread_pct": self._safety_gate.config.max_spread_pct,
                "max_drawdown_pct": self._safety_gate.config.max_drawdown_pct,
                "max_consecutive_losses": self._safety_gate.config.max_consecutive_losses,
                "min_system_health": self._safety_gate.config.min_system_health,
            },
            "sizing_config": {
                "max_risk_per_trade_pct": self._sizing.config.max_risk_per_trade_pct,
                "max_lot_size": self._sizing.config.max_lot_size,
                "confidence_scaling": self._sizing.config.confidence_scaling_enabled,
                "edge_scaling": self._sizing.config.edge_scaling_enabled,
            },
            "audit": self._audit.get_stats(),
            "latency": {
                "order_count": self._latency.order_count,
                "failure_count": self._latency.failure_count,
            },
            "risk_context": {
                "drawdown_pct": self._current_drawdown_pct,
                "consecutive_losses": self._consecutive_losses,
                "daily_risk_used_pct": self._daily_risk_used_pct,
                "system_health_score": self._system_health_score,
            },
        }

    def _get_simulated_price(self, symbol: str) -> float:
        base_prices = {
            "EURUSD": 1.0850, "GBPUSD": 1.2650, "USDJPY": 150.50,
            "USDCHF": 0.8850, "AUDUSD": 0.6550, "USDCAD": 1.3600,
            "NZDUSD": 0.6000, "EURGBP": 0.8570, "EURJPY": 163.50,
            "GBPJPY": 190.50,
        }
        return base_prices.get(symbol.upper(), 100.00)
