from __future__ import annotations

from dataclasses import field
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory
from forex_ai_system.risk_management import RiskManager

settings = get_settings()


class ExecutionResult:
    success: bool
    ticket: int | None = None
    price: float | None = None
    volume: float | None = None
    message: str = ""
    error: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


class TradeExecutor:
    def __init__(self):
        self.provider = DataProviderFactory.create_provider()
        self.risk_manager = RiskManager()
        self.allowed_to_trade = settings.allow_trading
        self.demo_mode = settings.demo_mode

    async def execute_signal(
        self,
        signal: dict[str, Any],
        user_id: int,
        account_id: int,
    ) -> ExecutionResult:
        if not self.allowed_to_trade:
            if self.demo_mode:
                return await self._simulate_execution(signal)
            return ExecutionResult(
                success=False,
                message="Trading is disabled. Set ALLOW_TRADING=true to enable.",
                error="trading_disabled",
            )

        risk_check = await self.risk_manager.validate_trade(
            symbol=signal["symbol"],
            direction=signal["direction"],
            volume=self._calculate_volume(signal, user_id),
            price=signal["entry_price"],
            user_id=user_id,
            account_id=account_id,
        )

        if not risk_check["allowed"]:
            return ExecutionResult(
                success=False,
                message=f"Trade rejected by risk management: {risk_check['reason']}",
                error="risk_rejected",
            )

        if self.demo_mode:
            return await self._simulate_execution(signal)

        return await self._real_execution(signal)

    async def _real_execution(self, signal: dict[str, Any]) -> ExecutionResult:
        try:
            result = await self.provider.place_order(
                symbol=signal["symbol"],
                type=signal["direction"],
                volume=signal.get("volume", 0.1),
                sl=signal.get("stop_loss"),
                tp=signal.get("take_profit"),
                comment=f"AI Signal - {signal.get('strength', 'neutral')}",
            )

            if result:
                return ExecutionResult(
                    success=True,
                    ticket=result.get("ticket"),
                    price=result.get("price"),
                    volume=result.get("volume"),
                    message=f"Order executed successfully. Ticket: {result.get('ticket')}",
                )
            return ExecutionResult(
                success=False,
                message="Order execution failed",
                error="execution_failed",
            )

        except Exception as e:
            logger.error(f"Execution error: {e}")
            return ExecutionResult(
                success=False,
                message=f"Execution error: {e}",
                error="execution_error",
            )

    async def _simulate_execution(self, signal: dict[str, Any]) -> ExecutionResult:
        logger.info(f"SIMULATED: {signal['direction']} {signal['symbol']} @ {signal['entry_price']}")
        return ExecutionResult(
            success=True,
            ticket=hash(f"{signal['symbol']}_{datetime.now()}") % 1000000,
            price=signal["entry_price"],
            volume=signal.get("volume", 0.1),
            message=f"SIMULATED: {signal['direction'].upper()} {signal['symbol']} at {signal['entry_price']}",
        )

    async def close_trade(self, ticket: int) -> ExecutionResult:
        if self.demo_mode:
            return ExecutionResult(
                success=True,
                message=f"SIMULATED: Position {ticket} closed",
            )

        try:
            success = await self.provider.close_position(ticket)
            if success:
                return ExecutionResult(
                    success=True,
                    message=f"Position {ticket} closed successfully",
                )
            return ExecutionResult(
                success=False,
                message=f"Failed to close position {ticket}",
                error="close_failed",
            )
        except Exception as e:
            logger.error(f"Close position error: {e}")
            return ExecutionResult(
                success=False,
                message=f"Error closing position: {e}",
                error="close_error",
            )

    async def modify_trade(
        self, ticket: int, sl: float | None = None, tp: float | None = None
    ) -> ExecutionResult:
        if self.demo_mode:
            return ExecutionResult(
                success=True,
                message=f"SIMULATED: Position {ticket} modified",
            )

        try:
            success = await self.provider.modify_position(ticket, sl=sl, tp=tp)
            if success:
                return ExecutionResult(
                    success=True,
                    message=f"Position {ticket} modified successfully",
                )
            return ExecutionResult(
                success=False,
                message=f"Failed to modify position {ticket}",
                error="modify_failed",
            )
        except Exception as e:
            logger.error(f"Modify position error: {e}")
            return ExecutionResult(
                success=False,
                message=f"Error modifying position: {e}",
                error="modify_error",
            )

    def _calculate_volume(self, signal: dict[str, Any], user_id: int) -> float:
        return signal.get("volume", 0.1)

    async def get_open_positions(self) -> list[dict[str, Any]]:
        return await self.provider.get_positions()

    async def get_account_summary(self) -> dict[str, Any]:
        return await self.provider.get_account_info()
