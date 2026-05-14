from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forex_ai_system.database.base import Base

if TYPE_CHECKING:
    from forex_ai_system.database.models.account import Account
    from forex_ai_system.database.models.user import User


class TradeStatus(enum.StrEnum):
    PENDING = "pending"
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"


class TradeDirection(enum.StrEnum):
    BUY = "buy"
    SELL = "sell"
    BUY_LIMIT = "buy_limit"
    SELL_LIMIT = "sell_limit"
    BUY_STOP = "buy_stop"
    SELL_STOP = "sell_stop"


class TradeType(enum.StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"


class Trade(Base):
    __tablename__ = "trades"
    __table_args__ = (
        CheckConstraint("volume > 0", name="ck_trades_volume_positive"),
        CheckConstraint("entry_price > 0", name="ck_trades_entry_price_positive"),
        CheckConstraint("lot_size > 0", name="ck_trades_lot_size_positive"),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    direction: Mapped[TradeDirection] = mapped_column(Enum(TradeDirection), nullable=False)
    trade_type: Mapped[TradeType] = mapped_column(Enum(TradeType), default=TradeType.MARKET, nullable=False)
    status: Mapped[TradeStatus] = mapped_column(Enum(TradeStatus), default=TradeStatus.PENDING, nullable=False)
    volume: Mapped[float] = mapped_column(Float, nullable=False)
    lot_size: Mapped[float] = mapped_column(Float, nullable=False)

    # Prices
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    current_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    take_profit: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Pips
    entry_pip: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_loss_pips: Mapped[int | None] = mapped_column(Integer, nullable=True)
    take_profit_pips: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pip_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    pips_gained: Mapped[float | None] = mapped_column(Float, nullable=True)

    # P&L
    profit_loss: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    profit_loss_pips: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    profit_loss_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    commission: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    swap: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Risk
    risk_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    risk_reward_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    risk_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Time
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # MT5
    mt5_ticket: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    mt5_magic_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mt5_comment: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Strategy
    strategy_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    signal_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Notes
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tags: Mapped[str | None] = mapped_column(String(500), nullable=True)

    user: Mapped[User] = relationship(back_populates="trades")
    account: Mapped[Account] = relationship(back_populates="trades")

    def __repr__(self) -> str:
        return f"<Trade(id={self.id}, {self.symbol} {self.direction} @ {self.entry_price})>"
