from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forex_ai_system.database.base import Base

if TYPE_CHECKING:
    from forex_ai_system.database.models.trade import Trade
    from forex_ai_system.database.models.user import User


class AccountType(enum.StrEnum):
    DEMO = "demo"
    LIVE = "live"
    FUNDED = "funded"


class AccountStatus(enum.StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    CLOSED = "closed"
    PENDING = "pending"


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("leverage > 0 AND leverage <= 1000", name="ck_accounts_leverage_range"),
        CheckConstraint("balance >= 0", name="ck_accounts_balance_non_negative"),
        CheckConstraint("equity >= 0", name="ck_accounts_equity_non_negative"),
        CheckConstraint("margin_level >= 0", name="ck_accounts_margin_level_non_negative"),
        CheckConstraint("win_rate BETWEEN 0 AND 100", name="ck_accounts_win_rate_range"),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    account_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    broker: Mapped[str] = mapped_column(String(100), nullable=False)
    account_type: Mapped[AccountType] = mapped_column(Enum(AccountType), default=AccountType.DEMO, nullable=False)
    status: Mapped[AccountStatus] = mapped_column(Enum(AccountStatus), default=AccountStatus.PENDING, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    leverage: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    balance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    equity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    margin: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    free_margin: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    margin_level: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    daily_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    weekly_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    monthly_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_deposits: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_withdrawals: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    winning_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    losing_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    win_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    profit_factor: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_drawdown: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    current_drawdown: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="accounts")
    trades: Mapped[list[Trade]] = relationship(back_populates="account", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Account(id={self.id}, number={self.account_number}, broker={self.broker})>"
