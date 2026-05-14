from __future__ import annotations

import enum

from sqlalchemy import Boolean, CheckConstraint, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forex_ai_system.database.base import Base


class StrategyType(enum.StrEnum):
    TREND_FOLLOWING = "trend_following"
    MEAN_REVERSION = "mean_reversion"
    BREAKOUT = "breakout"
    MOMENTUM = "momentum"
    SCALPING = "scalping"
    SWING = "swing"
    GRID = "grid"
    MARTINGALE = "martingale"
    HEDGING = "hedging"
    ARBITRAGE = "arbitrage"
    ML_BASED = "ml_based"
    CUSTOM = "custom"


class Strategy(Base):
    __tablename__ = "strategies"
    __table_args__ = (
        CheckConstraint("risk_per_trade BETWEEN 0 AND 100", name="ck_strategies_risk_per_trade_range"),
        CheckConstraint("max_open_trades > 0", name="ck_strategies_max_open_trades_positive"),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    strategy_type: Mapped[StrategyType] = mapped_column(Enum(StrategyType), nullable=False)
    symbols: Mapped[str] = mapped_column(String(500), nullable=False)
    timeframes: Mapped[str] = mapped_column(String(100), nullable=False)

    # Entry logic
    entry_logic: Mapped[str] = mapped_column(Text, nullable=False)
    exit_logic: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk_management: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Parameters
    risk_per_trade: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    max_open_trades: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    default_stop_loss_pips: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    default_take_profit_pips: Mapped[int] = mapped_column(Integer, default=60, nullable=False)

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    version: Mapped[str] = mapped_column(String(10), default="1.0", nullable=False)

    # ML model association
    ml_model_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ml_model_version: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Performance
    total_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    winning_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    losing_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    win_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_drawdown: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Code
    strategy_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    parameters: Mapped[list[StrategyParameter]] = relationship(back_populates="strategy", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Strategy(id={self.id}, name={self.name}, type={self.strategy_type})>"


class StrategyParameter(Base):
    __tablename__ = "strategy_parameters"

    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    param_type: Mapped[str] = mapped_column(String(50), default="float", nullable=False)
    min_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    step: Mapped[float | None] = mapped_column(Float, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    strategy: Mapped[Strategy] = relationship(back_populates="parameters")
