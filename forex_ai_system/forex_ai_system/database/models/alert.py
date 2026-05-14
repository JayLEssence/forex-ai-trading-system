from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forex_ai_system.database.base import Base

if TYPE_CHECKING:
    from forex_ai_system.database.models.user import User


class AlertType(enum.StrEnum):
    PRICE_ALERT = "price_alert"
    SIGNAL_ALERT = "signal_alert"
    RISK_ALERT = "risk_alert"
    NEWS_ALERT = "news_alert"
    TRADE_ALERT = "trade_alert"
    SYSTEM_ALERT = "system_alert"
    ECONOMIC_ALERT = "economic_alert"
    VOLATILITY_ALERT = "volatility_alert"


class AlertSeverity(enum.StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
    EMERGENCY = "emergency"


class Alert(Base):
    __tablename__ = "alerts"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    alert_type: Mapped[AlertType] = mapped_column(Enum(AlertType), nullable=False)
    severity: Mapped[AlertSeverity] = mapped_column(Enum(AlertSeverity), default=AlertSeverity.INFO, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    # Optional references
    symbol: Mapped[str | None] = mapped_column(String(20), nullable=True)
    trade_id: Mapped[int | None] = mapped_column(nullable=True)
    signal_id: Mapped[int | None] = mapped_column(nullable=True)
    rule_id: Mapped[int | None] = mapped_column(nullable=True)

    # Delivery
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_delivered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    delivered_via: Mapped[str | None] = mapped_column(String(50), nullable=True)
    delivery_status: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Action
    action_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    action_taken: Mapped[str | None] = mapped_column(String(255), nullable=True)
    action_taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Expiration
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="alerts")

    def __repr__(self) -> str:
        return f"<Alert(id={self.id}, type={self.alert_type}, severity={self.severity})>"
