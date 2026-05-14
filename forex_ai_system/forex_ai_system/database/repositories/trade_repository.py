from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, select

from forex_ai_system.database.models.trade import Trade, TradeDirection, TradeStatus, TradeType
from forex_ai_system.database.repositories.base import BaseRepository


class TradeRepository(BaseRepository):
    async def create_trade(
        self,
        user_id: int,
        account_id: int,
        symbol: str,
        direction: TradeDirection,
        volume: float,
        entry_price: float,
        trade_type: TradeType = TradeType.MARKET,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        mt5_ticket: int | None = None,
        signal_id: int | None = None,
        ai_confidence: float | None = None,
        **kwargs,
    ) -> Trade:
        trade = Trade(
            user_id=user_id,
            account_id=account_id,
            symbol=symbol,
            direction=direction,
            trade_type=trade_type,
            status=TradeStatus.OPEN,
            volume=volume,
            lot_size=volume,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            mt5_ticket=mt5_ticket,
            signal_id=signal_id,
            ai_confidence=ai_confidence,
            opened_at=datetime.now(),
            **{k: v for k, v in kwargs.items() if hasattr(Trade, k)},
        )
        return await self.create(trade)

    async def get_open_trades(self, account_id: int | None = None) -> Sequence[Trade]:
        filters: dict[str, Any] = {"status": TradeStatus.OPEN}
        if account_id is not None:
            filters["account_id"] = account_id
        return await self.get_multi(Trade, filters=filters)

    async def get_trades_by_symbol(
        self, symbol: str, limit: int = 50
    ) -> Sequence[Trade]:
        return await self.get_multi(
            Trade, filters={"symbol": symbol}, limit=limit, order_by="created_at"
        )

    async def close_trade(
        self, trade_id: int, exit_price: float, reason: str = "manual"
    ) -> Trade | None:
        trade = await self.get(Trade, trade_id)
        if trade is None or trade.status != TradeStatus.OPEN:
            return None
        pnl = (exit_price - trade.entry_price) * trade.volume * 100000
        if trade.direction in (TradeDirection.SELL, TradeDirection.SELL_LIMIT, TradeDirection.SELL_STOP):
            pnl = -pnl
        trade.exit_price = exit_price
        trade.profit_loss = pnl
        trade.status = TradeStatus.CLOSED
        trade.closed_at = datetime.now()
        trade.closed_reason = reason
        await self.session.flush()
        await self.session.refresh(trade)
        return trade

    async def get_recent_trades(
        self, account_id: int, days: int = 30
    ) -> Sequence[Trade]:
        cutoff = datetime.now() - timedelta(days=days)
        stmt = select(Trade).where(
            and_(Trade.account_id == account_id, Trade.created_at >= cutoff)
        ).order_by(Trade.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_trade_statistics(self, account_id: int) -> dict[str, Any]:
        trades = await self.get_multi(
            Trade, filters={"account_id": account_id}
        )
        total = len(trades)
        if total == 0:
            return {"total": 0}
        winning = [t for t in trades if t.profit_loss > 0]
        losing = [t for t in trades if t.profit_loss <= 0]
        total_profit = sum(t.profit_loss for t in winning)
        total_loss = abs(sum(t.profit_loss for t in losing))
        return {
            "total": total,
            "winning": len(winning),
            "losing": len(losing),
            "win_rate": len(winning) / total if total > 0 else 0,
            "profit_factor": total_profit / total_loss if total_loss > 0 else float("inf"),
            "net_profit": sum(t.profit_loss for t in trades),
            "avg_win": total_profit / len(winning) if winning else 0,
            "avg_loss": total_loss / len(losing) if losing else 0,
        }
