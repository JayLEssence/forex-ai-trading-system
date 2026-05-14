from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Enum, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forex_ai_system.database.base import Base

if TYPE_CHECKING:
    from forex_ai_system.database.models.user import User


class SignalType(enum.StrEnum):
    TECHNICAL = "technical"
    FUNDAMENTAL = "fundamental"
    ML_PREDICTION = "ml_prediction"
    PATTERN = "pattern"
    SENTIMENT = "sentiment"
    NEWS = "news"
    COMPOSITE = "composite"


class SignalStrength(enum.StrEnum):
    STRONG_BUY = "strong_buy"
    BUY = "buy"
    NEUTRAL_BUY = "neutral_buy"
    NEUTRAL = "neutral"
    NEUTRAL_SELL = "neutral_sell"
    SELL = "sell"
    STRONG_SELL = "strong_sell"


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        CheckConstraint("confidence BETWEEN 0 AND 1", name="ck_signals_confidence_range"),
        CheckConstraint("entry_price > 0", name="ck_signals_entry_price_positive"),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    signal_type: Mapped[SignalType] = mapped_column(Enum(SignalType), nullable=False)
    direction: Mapped[SignalStrength] = mapped_column(Enum(SignalStrength), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(10), default="1h", nullable=False)

    # Price levels
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    target_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_loss_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_price: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Risk
    risk_reward_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_loss: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Analysis
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    indicators_used: Mapped[str] = mapped_column(Text, nullable=True)
    market_regime: Mapped[str | None] = mapped_column(String(50), nullable=True)
    volatility_state: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # ML
    ml_model_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    ml_prediction: Mapped[float | None] = mapped_column(Float, nullable=True)
    ml_probability: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Sentiment
    sentiment_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    news_sentiment: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Status
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    is_executed: Mapped[bool] = mapped_column(default=False, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Multi-timeframe
    m1_trend: Mapped[str | None] = mapped_column(String(10), nullable=True)
    m5_trend: Mapped[str | None] = mapped_column(String(10), nullable=True)
    m15_trend: Mapped[str | None] = mapped_column(String(10), nullable=True)
    m30_trend: Mapped[str | None] = mapped_column(String(10), nullable=True)
    h1_trend: Mapped[str | None] = mapped_column(String(10), nullable=True)
    h4_trend: Mapped[str | None] = mapped_column(String(10), nullable=True)
    d1_trend: Mapped[str | None] = mapped_column(String(10), nullable=True)

    user: Mapped[User] = relationship(back_populates="signals")

    def __repr__(self) -> str:
        return f"<Signal(id={self.id}, {self.symbol} {self.direction} @ {self.confidence:.1%})>"
