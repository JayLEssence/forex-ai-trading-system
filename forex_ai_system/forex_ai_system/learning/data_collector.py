from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger

from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory

settings = get_settings()

TRAINING_SYMBOLS = [
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD",
    "AUDUSD", "NZDUSD", "XAUUSD", "BTCUSD",
]

TRAINING_TIMEFRAMES = ["1h", "4h", "1d"]

COLLECTION_BARS = 2000


class DataCollector:
    def __init__(self):
        self.warehouse_dir: Path = settings.data_dir / "training_data"
        self.warehouse_dir.mkdir(parents=True, exist_ok=True)
        self.provider = DataProviderFactory.create_provider()
        self.symbols = TRAINING_SYMBOLS
        self.timeframes = TRAINING_TIMEFRAMES

    def _warehouse_path(self, symbol: str, timeframe: str) -> Path:
        return self.warehouse_dir / f"{symbol}_{timeframe}.parquet"

    async def collect_daily(self) -> dict[str, int]:
        stats: dict[str, int] = {}
        for symbol in self.symbols:
            for tf in self.timeframes:
                key = f"{symbol}_{tf}"
                try:
                    new_rows = await self._collect_symbol(symbol, tf)
                    stats[key] = new_rows
                except Exception as e:
                    logger.warning(f"Data collection failed for {key}: {e}")
                    stats[key] = 0
        total = sum(stats.values())
        logger.info(f"Data collection complete: {total} new rows across {len(stats)} pairs")
        return stats

    async def _collect_symbol(self, symbol: str, timeframe: str) -> int:
        df = await self.provider.get_rates(symbol, timeframe, bars=COLLECTION_BARS)
        if df is None or df.empty:
            logger.warning(f"No data returned for {symbol} {timeframe}")
            return 0

        df = df.copy()
        if "timestamp" not in df.columns and df.index.name == "timestamp":
            df = df.reset_index()
        elif "timestamp" not in df.columns and df.index.name is None:
            df["timestamp"] = pd.Timestamp.now(tz=UTC)
        elif "timestamp" not in df.columns:
            df["timestamp"] = pd.Timestamp.now(tz=UTC)

        df["collected_at"] = datetime.now(UTC).isoformat()

        if "timestamp" in df.columns:
            df.set_index("timestamp", inplace=True)

        path = self._warehouse_path(symbol, timeframe)
        existing_rows = 0

        if path.exists():
            try:
                existing = pd.read_parquet(path)
                existing_rows = len(existing)
                combined = pd.concat([existing, df])
                combined = combined[~combined.index.duplicated(keep="last")]
                combined.sort_index(inplace=True)
                combined.to_parquet(path)
            except Exception as e:
                logger.warning(f"Merge failed for {path}, overwriting: {e}")
                df.to_parquet(path)
        else:
            df.to_parquet(path)

        new_rows = 0 if existing_rows == 0 else len(df)
        logger.debug(f"Collected {new_rows} new bars for {symbol} {timeframe}")
        return new_rows

    def get_training_data(
        self,
        symbol: str,
        timeframe: str,
        max_bars: int | None = None,
        end_date: datetime | None = None,
    ) -> pd.DataFrame | None:
        path = self._warehouse_path(symbol, timeframe)
        if not path.exists():
            return None
        try:
            df = pd.read_parquet(path)
            if end_date:
                df = df[df.index <= pd.Timestamp(end_date)]
            if max_bars and len(df) > max_bars:
                df = df.tail(max_bars)
            return df
        except Exception as e:
            logger.error(f"Failed to read training data {path}: {e}")
            return None

    def get_data_split(
        self,
        symbol: str,
        timeframe: str,
        holdout_days: int = 14,
    ) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
        path = self._warehouse_path(symbol, timeframe)
        if not path.exists():
            return None, None
        try:
            df = pd.read_parquet(path).sort_index()
            if df.empty or len(df) < 100:
                return None, None
            cutoff = df.index[-1] - pd.Timedelta(days=holdout_days)
            train = df[df.index < cutoff]
            holdout = df[df.index >= cutoff]
            if len(train) < 100:
                return None, None
            return train, holdout
        except Exception as e:
            logger.error(f"Failed to split data {path}: {e}")
            return None, None

    def get_all_training_data(
        self, max_bars: int | None = None
    ) -> dict[str, pd.DataFrame]:
        result: dict[str, pd.DataFrame] = {}
        for symbol in self.symbols:
            for tf in self.timeframes:
                key = f"{symbol}_{tf}"
                df = self.get_training_data(symbol, tf, max_bars)
                if df is not None and not df.empty:
                    result[key] = df
        return result

    def get_data_summary(self) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "warehouse_dir": str(self.warehouse_dir),
            "symbols": self.symbols,
            "timeframes": self.timeframes,
            "collections": {},
            "total_bars": 0,
        }
        for symbol in self.symbols:
            for tf in self.timeframes:
                key = f"{symbol}_{tf}"
                path = self._warehouse_path(symbol, tf)
                if path.exists():
                    try:
                        df = pd.read_parquet(path)
                        size_mb = path.stat().st_size / (1024 * 1024)
                        summary["collections"][key] = {
                            "bars": len(df),
                            "date_range": (
                                str(df.index[0]) if not df.empty else None,
                                str(df.index[-1]) if not df.empty else None,
                            ),
                            "size_mb": round(size_mb, 2),
                        }
                        summary["total_bars"] += len(df)
                    except Exception as e:
                        summary["collections"][key] = {"error": str(e)}
        return summary
