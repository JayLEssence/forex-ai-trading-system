from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from forex_ai_system.database.base import Base


class SignalOutcome(enum.StrEnum):
    CORRECT = "correct"
    INCORRECT = "incorrect"
    NEUTRAL = "neutral"
    PARTIAL_SUCCESS = "partial_success"
    PENDING = "pending"


class ValidationInterval(enum.StrEnum):
    MIN_15 = "15m"
    MIN_30 = "30m"
    HOUR_1 = "1h"
    HOUR_4 = "4h"


class ValidationSignal(Base):
    __tablename__ = "validation_signals"
    __table_args__ = (
        CheckConstraint("confidence BETWEEN 0 AND 1", name="ck_validation_confidence_range"),
        CheckConstraint("edge_strength_score BETWEEN 0 AND 100", name="ck_validation_edge_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    signal_uuid: Mapped[str] = mapped_column(
        String(36), unique=True, nullable=False, default=lambda: str(uuid.uuid4()), index=True
    )
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    edge_strength_score: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    take_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_method: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model_agreement: Mapped[float | None] = mapped_column(Float, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    strength: Mapped[str | None] = mapped_column(String(20), nullable=True)
    signal_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<ValidationSignal(id={self.id}, {self.symbol} {self.direction} @ {self.confidence:.0%})>"


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    signal_id: Mapped[int] = mapped_column(index=True, nullable=False)
    signal_uuid: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    interval: Mapped[str] = mapped_column(String(5), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    price_at_signal: Mapped[float] = mapped_column(Float, nullable=False)
    price_at_evaluation: Mapped[float] = mapped_column(Float, nullable=False)
    price_change_pct: Mapped[float] = mapped_column(Float, nullable=False)
    max_favorable_excursion: Mapped[float] = mapped_column(Float, nullable=False)
    max_adverse_excursion: Mapped[float] = mapped_column(Float, nullable=False)
    actual_direction: Mapped[str] = mapped_column(String(10), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), default=SignalOutcome.PENDING.value, nullable=False)
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    def __repr__(self) -> str:
        return f"<ValidationResult(signal={self.signal_id}, interval={self.interval}, outcome={self.outcome})>"


class ValidationMetricsSnapshot(Base):
    __tablename__ = "validation_metrics_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    symbol: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_signals: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    win_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    loss_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    neutral_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    partial_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    win_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    loss_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    avg_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    avg_edge_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    avg_return_per_signal: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    profit_factor: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    false_positive_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fallback_signal_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fallback_win_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    edge_correlation: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    confidence_calibration_error: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    session_data: Mapped[str | None] = mapped_column(Text, nullable=True)
    symbol_data: Mapped[str | None] = mapped_column(Text, nullable=True)
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<ValidationMetricsSnapshot(id={self.id}, win_rate={self.win_rate:.1%})>"
