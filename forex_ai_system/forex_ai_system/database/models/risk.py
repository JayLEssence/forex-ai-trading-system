from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from forex_ai_system.database.base import Base


class RiskRuleType(enum.StrEnum):
    MAX_DRAWDOWN = "max_drawdown"
    MAX_DAILY_LOSS = "max_daily_loss"
    MAX_POSITION_SIZE = "max_position_size"
    MAX_LEVERAGE = "max_leverage"
    MAX_OPEN_TRADES = "max_open_trades"
    MAX_CORRELATION = "max_correlation"
    MIN_STOP_LOSS = "min_stop_loss"
    MAX_SPREAD = "max_spread"
    MAX_SLIPPAGE = "max_slippage"
    TRADING_HOURS = "trading_hours"
    NEWS_FILTER = "news_filter"
    VOLATILITY_FILTER = "volatility_filter"


class RiskRuleAction(enum.StrEnum):
    BLOCK = "block"
    WARN = "warn"
    LOG = "log"
    REDUCE = "reduce"
    CLOSE_POSITIONS = "close_positions"


class RiskRule(Base):
    __tablename__ = "risk_rules"
    __table_args__ = (
        CheckConstraint("priority >= 0", name="ck_risk_rules_priority_non_negative"),
        CheckConstraint("length(name) > 0", name="ck_risk_rules_name_not_empty"),
    )

    user_id: Mapped[int] = mapped_column(index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    rule_type: Mapped[RiskRuleType] = mapped_column(Enum(RiskRuleType), nullable=False)
    action: Mapped[RiskRuleAction] = mapped_column(Enum(RiskRuleAction), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)

    # Threshold values
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    comparison: Mapped[str | None] = mapped_column(String(10), default="gte", nullable=True)

    # Time-based
    start_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    end_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    days_of_week: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Scope
    symbol_filter: Mapped[str | None] = mapped_column(String(500), nullable=True)
    account_types: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Notification
    notify_user: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notify_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<RiskRule(id={self.id}, name={self.name}, type={self.rule_type})>"


class RiskEvent(Base):
    __tablename__ = "risk_events"

    user_id: Mapped[int] = mapped_column(index=True, nullable=False)
    rule_id: Mapped[int] = mapped_column(index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="warning", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    symbol: Mapped[str | None] = mapped_column(String(20), nullable=True)
    current_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    action_taken: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    def __repr__(self) -> str:
        return f"<RiskEvent(id={self.id}, type={self.event_type}, severity={self.severity})>"
