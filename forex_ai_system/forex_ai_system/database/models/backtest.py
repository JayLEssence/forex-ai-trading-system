from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forex_ai_system.database.base import Base


class BacktestStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[BacktestStatus] = mapped_column(Enum(BacktestStatus), default=BacktestStatus.PENDING, nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False)
    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    initial_balance: Mapped[float] = mapped_column(Float, nullable=False)
    parameters: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    result: Mapped[BacktestResult | None] = relationship(back_populates="backtest_run", uselist=False, cascade="all, delete-orphan")
    trades: Mapped[list[BacktestTrade]] = relationship(back_populates="backtest_run", cascade="all, delete-orphan")


class BacktestResult(Base):
    __tablename__ = "backtest_results"

    backtest_run_id: Mapped[int] = mapped_column(ForeignKey("backtest_runs.id"), index=True, nullable=False)
    total_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    winning_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    losing_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    win_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_loss: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    net_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    profit_factor: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    expected_payoff: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    sharpe_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    sortino_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    calmar_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_drawdown: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_drawdown_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_drawdown_duration: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    final_balance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_return: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_return_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    average_win: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    average_loss: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    largest_win: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    largest_loss: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    average_hold_bars: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    kelly_criterion: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    recovery_factor: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    risk_of_ruin: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    equity_curve_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    drawdown_curve_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    monthly_returns_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    trade_distribution_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    backtest_run: Mapped[BacktestRun] = relationship(back_populates="result")


class BacktestTrade(Base):
    __tablename__ = "backtest_trades"

    backtest_run_id: Mapped[int] = mapped_column(ForeignKey("backtest_runs.id"), index=True, nullable=False)
    trade_number: Mapped[int] = mapped_column(Integer, nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    exit_price: Mapped[float] = mapped_column(Float, nullable=False)
    entry_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    exit_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    volume: Mapped[float] = mapped_column(Float, nullable=False)
    stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    take_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    profit_loss: Mapped[float] = mapped_column(Float, nullable=False)
    profit_loss_pips: Mapped[float] = mapped_column(Float, nullable=False)
    profit_loss_percent: Mapped[float] = mapped_column(Float, nullable=False)
    risk_reward_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    exit_reason: Mapped[str] = mapped_column(String(50), nullable=False)
    bars_held: Mapped[int] = mapped_column(Integer, nullable=False)
    signal_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    backtest_run: Mapped[BacktestRun] = relationship(back_populates="trades")
