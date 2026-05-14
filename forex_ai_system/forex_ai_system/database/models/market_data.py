from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import DateTime, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from forex_ai_system.database.base import Base


class Timeframe(enum.StrEnum):
    M1 = "1m"
    M5 = "5m"
    M15 = "15m"
    M30 = "30m"
    H1 = "1h"
    H4 = "4h"
    D1 = "1d"
    W1 = "1w"
    MN1 = "1mo"


class ForexPair(enum.StrEnum):
    EURUSD = "EURUSD"
    GBPUSD = "GBPUSD"
    USDJPY = "USDJPY"
    USDCHF = "USDCHF"
    USDCAD = "USDCAD"
    AUDUSD = "AUDUSD"
    NZDUSD = "NZDUSD"
    EURGBP = "EURGBP"
    EURJPY = "EURJPY"
    GBPJPY = "GBPJPY"
    EURCHF = "EURCHF"
    GBPCHF = "GBPCHF"
    AUDJPY = "AUDJPY"
    CADJPY = "CADJPY"
    CHFJPY = "CHFJPY"
    EURAUD = "EURAUD"
    GBPAUD = "GBPAUD"
    EURCAD = "EURCAD"
    GBPCAD = "GBPCAD"
    AUDCAD = "AUDCAD"
    NZDCAD = "NZDCAD"
    AUDNZD = "AUDNZD"
    XAUUSD = "XAUUSD"
    XAGUSD = "XAGUSD"
    BTCUSD = "BTCUSD"
    ETHUSD = "ETHUSD"


class MarketData(Base):
    __tablename__ = "market_data"

    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False, index=True)

    # OHLCV
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Spread & ticks
    spread: Mapped[float | None] = mapped_column(Float, nullable=True)
    tick_volume: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Timestamp
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    is_complete: Mapped[bool] = mapped_column(default=False, nullable=False)

    def __repr__(self) -> str:
        return f"<MarketData({self.symbol} {self.timeframe} @ {self.timestamp})>"
