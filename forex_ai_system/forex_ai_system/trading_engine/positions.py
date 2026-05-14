from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from loguru import logger

from forex_ai_system.market_data import DataProviderFactory
from forex_ai_system.trading_engine import TradeExecutor


@dataclass
class Position:
    ticket: int
    symbol: str
    direction: str
    volume: float
    entry_price: float
    current_price: float
    stop_loss: float | None = None
    take_profit: float | None = None
    profit: float = 0.0
    swap: float = 0.0
    commission: float = 0.0
    open_time: datetime | None = None
    magic: int = 0
    comment: str = ""


class PositionManager:
    def __init__(self):
        self.provider = DataProviderFactory.create_provider()

    async def get_all_positions(self) -> list[dict[str, Any]]:
        return await self.provider.get_positions()

    async def get_position_by_ticket(self, ticket: int) -> dict[str, Any] | None:
        positions = await self.provider.get_positions()
        for pos in positions:
            if pos.get("ticket") == ticket:
                return pos
        return None

    async def get_positions_by_symbol(self, symbol: str) -> list[dict[str, Any]]:
        positions = await self.provider.get_positions()
        return [p for p in positions if p.get("symbol") == symbol]

    async def get_total_profit(self) -> float:
        positions = await self.provider.get_positions()
        return sum(p.get("profit", 0) for p in positions)

    async def get_position_count(self) -> int:
        positions = await self.provider.get_positions()
        return len(positions)

    async def has_position(self, symbol: str) -> bool:
        positions = await self.provider.get_positions()
        return any(p.get("symbol") == symbol for p in positions)

    async def close_all_positions(self) -> int:
        positions = await self.provider.get_positions()
        closed = 0
        for pos in positions:
            try:
                executor = TradeExecutor()
                result = await executor.close_trade(pos.get("ticket"))
                if result.success:
                    closed += 1
            except Exception as e:
                logger.error(f"Failed to close position {pos.get('ticket')}: {e}")
        return closed

    async def get_positions_summary(self) -> dict[str, Any]:
        positions = await self.provider.get_positions()
        total_profit = sum(p.get("profit", 0) for p in positions)
        winning = [p for p in positions if p.get("profit", 0) > 0]
        losing = [p for p in positions if p.get("profit", 0) <= 0]

        return {
            "total_positions": len(positions),
            "total_profit": total_profit,
            "winning_positions": len(winning),
            "losing_positions": len(losing),
            "positions": positions,
        }
