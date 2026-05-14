from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from forex_ai_system.database.models.signal import Signal, SignalStrength, SignalType
from forex_ai_system.database.repositories.base import BaseRepository


class SignalRepository(BaseRepository):
    async def create_signal(
        self,
        user_id: int,
        symbol: str,
        direction: SignalStrength,
        confidence: float,
        entry_price: float,
        signal_type: SignalType = SignalType.COMPOSITE,
        timeframe: str = "1h",
        reason: str = "",
        stop_loss_price: float | None = None,
        target_price: float | None = None,
        market_regime: str | None = None,
        volatility_state: str | None = None,
        ml_prediction: float | None = None,
        ml_probability: float | None = None,
        sentiment_score: float | None = None,
        **kwargs,
    ) -> Signal:
        signal = Signal(
            user_id=user_id,
            symbol=symbol,
            signal_type=signal_type,
            direction=direction,
            confidence=confidence,
            timeframe=timeframe,
            entry_price=entry_price,
            reason=reason,
            stop_loss_price=stop_loss_price,
            target_price=target_price,
            market_regime=market_regime,
            volatility_state=volatility_state,
            ml_prediction=ml_prediction,
            ml_probability=ml_probability,
            sentiment_score=sentiment_score,
            **{k: v for k, v in kwargs.items() if hasattr(Signal, k)},
        )
        return await self.create(signal)

    async def get_active_signals(self, user_id: int) -> Sequence[Signal]:
        return await self.get_multi(
            Signal, filters={"user_id": user_id, "is_active": True}
        )

    async def get_signals_by_symbol(
        self, symbol: str, limit: int = 100
    ) -> Sequence[Signal]:
        return await self.get_multi(
            Signal, filters={"symbol": symbol}, limit=limit, order_by="created_at"
        )

    async def get_recent_signals(
        self, user_id: int, limit: int = 50
    ) -> Sequence[Signal]:
        return await self.get_multi(
            Signal, filters={"user_id": user_id}, limit=limit, order_by="created_at"
        )

    async def get_accuracy_stats(self, symbol: str | None = None) -> dict[str, Any]:
        filters: dict[str, Any] = {"is_executed": True}
        if symbol:
            filters["symbol"] = symbol
        signals = await self.get_multi(Signal, filters=filters)
        total = len(signals)
        if total == 0:
            return {"total": 0}
        correct = sum(
            1 for s in signals
            if (s.direction in (SignalStrength.BUY, SignalStrength.STRONG_BUY) and s.current_price and s.current_price > s.entry_price)
            or (s.direction in (SignalStrength.SELL, SignalStrength.STRONG_SELL) and s.current_price and s.current_price < s.entry_price)
        )
        return {
            "total": total,
            "correct": correct,
            "accuracy": correct / total if total > 0 else 0,
        }
