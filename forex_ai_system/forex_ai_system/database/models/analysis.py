from __future__ import annotations

from sqlalchemy import Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from forex_ai_system.database.base import Base


class TechnicalIndicator(Base):
    __tablename__ = "technical_indicators"

    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    indicator_name: Mapped[str] = mapped_column(String(50), nullable=False)
    timestamp: Mapped[int] = mapped_column(index=True, nullable=False)

    # Indicator values
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    value2: Mapped[float | None] = mapped_column(Float, nullable=True)
    value3: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Signal
    signal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    strength: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Metadata
    parameters: Mapped[str | None] = mapped_column(String(500), nullable=True)

    def __repr__(self) -> str:
        return f"<TechnicalIndicator({self.symbol} {self.indicator_name} @ {self.timestamp})>"


class PatternRecognition(Base):
    __tablename__ = "pattern_recognition"

    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    pattern_name: Mapped[str] = mapped_column(String(100), nullable=False)
    timestamp: Mapped[int] = mapped_column(index=True, nullable=False)

    pattern_type: Mapped[str] = mapped_column(String(50), nullable=False)
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    strength: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reliability: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Pattern details
    entry_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_reward_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Description
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    candle_positions: Mapped[str | None] = mapped_column(String(500), nullable=True)

    def __repr__(self) -> str:
        return f"<PatternRecognition({self.symbol} {self.pattern_name} @ {self.timestamp})>"


class SentimentAnalysis(Base):
    __tablename__ = "sentiment_analysis"

    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    timestamp: Mapped[int] = mapped_column(index=True, nullable=False)

    sentiment_score: Mapped[float] = mapped_column(Float, nullable=False)
    sentiment_label: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Compound scores
    positive_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    negative_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    neutral_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Article metadata
    article_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    top_keywords: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_urls: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<SentimentAnalysis({self.symbol} {self.sentiment_label} @ {self.timestamp})>"


class MarketRegime(Base):
    __tablename__ = "market_regimes"

    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    timestamp: Mapped[int] = mapped_column(index=True, nullable=False)

    regime: Mapped[str] = mapped_column(String(50), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)

    # Regime characteristics
    volatility_state: Mapped[str] = mapped_column(String(20), nullable=False)
    trend_state: Mapped[str] = mapped_column(String(20), nullable=False)
    momentum_state: Mapped[str] = mapped_column(String(20), nullable=False)

    # Metrics
    volatility: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    trend_strength: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    momentum: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mean_reversion_probability: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    breakout_probability: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Recommendation
    recommended_strategy: Mapped[str | None] = mapped_column(String(50), nullable=True)
    risk_adjustment: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    def __repr__(self) -> str:
        return f"<MarketRegime({self.symbol} {self.regime} @ {self.timestamp})>"
