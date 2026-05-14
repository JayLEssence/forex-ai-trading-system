from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

from forex_ai_system.config import get_settings

settings = get_settings()

MAX_ALLOWED_SPREAD_PCT = 0.05
MAX_CONSECUTIVE_GAPS = 5
MIN_BARS_FOR_QUALITY_CHECK = 20


class DataQualityReport:
    def __init__(self, symbol: str, timeframe: str):
        self.symbol = symbol
        self.timeframe = timeframe
        self.total_bars = 0
        self.gaps_found = 0
        self.gap_positions: list[int] = []
        self.outliers_detected = 0
        self.null_values = 0
        self.duplicate_timestamps = 0
        self.first_timestamp: datetime | None = None
        self.last_timestamp: datetime | None = None
        self.expected_bars = 0
        self.completeness_pct = 100.0
        self.spread_anomalies = 0
        self.flat_price_bars = 0
        self.errors: list[str] = []

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "total_bars": self.total_bars,
            "date_range": f"{self.first_timestamp} to {self.last_timestamp}",
            "gaps_found": self.gaps_found,
            "outliers_detected": self.outliers_detected,
            "null_values": self.null_values,
            "duplicate_timestamps": self.duplicate_timestamps,
            "spread_anomalies": self.spread_anomalies,
            "flat_price_bars": self.flat_price_bars,
            "completeness_pct": round(self.completeness_pct, 2),
            "errors": self.errors,
        }

    @property
    def is_usable(self) -> bool:
        return self.completeness_pct >= 80.0 and len(self.errors) == 0


class DataQualityMonitor:
    def __init__(self):
        self.recent_checks: deque[DataQualityReport] = deque(maxlen=100)

    def check_dataframe(self, df: pd.DataFrame, symbol: str = "", timeframe: str = "") -> DataQualityReport:
        report = DataQualityReport(symbol, timeframe)
        if df is None or df.empty:
            report.errors.append("Empty DataFrame")
            report.completeness_pct = 0.0
            self.recent_checks.append(report)
            return report

        report.total_bars = len(df)
        if df.index[0] is not None:
            report.first_timestamp = pd.Timestamp(df.index[0]).to_pydatetime()
        if df.index[-1] is not None:
            report.last_timestamp = pd.Timestamp(df.index[-1]).to_pydatetime()

        report.duplicate_timestamps = int(df.index.duplicated().sum())

        null_counts = df[["open", "high", "low", "close", "volume"]].isnull().sum().sum()
        report.null_values = int(null_counts)

        outliers = DataQualityMonitor._detect_outliers(df)
        report.outliers_detected = len(outliers)

        gaps = DataQualityMonitor._detect_gaps(df)
        report.gaps_found = len(gaps)
        report.gap_positions = gaps

        report.flat_price_bars = int((df["high"] == df["low"]).sum())

        if "spread" in df.columns:
            mean_spread = df["spread"].mean()
            spread_anomalies = df[df["spread"] > mean_spread * 5].shape[0]
            report.spread_anomalies = int(spread_anomalies)

        if len(df) >= 2:
            expected_freq = (df.index[-1] - df.index[0]) / len(df)
            if isinstance(expected_freq, pd.Timedelta):
                expected_minutes = expected_freq.total_seconds() / 60
                expected_bars = int((df.index[-1] - df.index[0]).total_seconds() / 60 / expected_minutes)
                report.expected_bars = max(expected_bars, report.total_bars)
                report.completeness_pct = min(100.0, round(report.total_bars / report.expected_bars * 100, 2))

        if len(df) < MIN_BARS_FOR_QUALITY_CHECK:
            report.errors.append(f"Insufficient bars: {len(df)} < {MIN_BARS_FOR_QUALITY_CHECK}")

        self.recent_checks.append(report)
        return report

    @staticmethod
    def _detect_outliers(df: pd.DataFrame, z_threshold: float = 3.0) -> list[int]:
        outliers = []
        for col in ["close", "volume"]:
            if col not in df.columns:
                continue
            z_scores = np.abs((df[col] - df[col].mean()) / df[col].std().replace(0, np.nan))
            outlier_idx = np.where(z_scores > z_threshold)[0].tolist()
            outliers.extend(outlier_idx)
        return list(set(outliers))

    @staticmethod
    def _detect_gaps(df: pd.DataFrame, max_gap_minutes: int = 120) -> list[int]:
        gaps = []
        if len(df) < 2:
            return gaps
        time_diffs = df.index[1:] - df.index[:-1]
        for i, diff in enumerate(time_diffs):
            if isinstance(diff, pd.Timedelta) and diff.total_seconds() > max_gap_minutes * 60:
                gaps.append(i + 1)
        return gaps

    @staticmethod
    def fill_gaps(df: pd.DataFrame, method: str = "ffill") -> pd.DataFrame:
        if df is None or df.empty:
            return df
        full_idx = pd.date_range(start=df.index[0], end=df.index[-1], freq=pd.tseries.frequencies.to_offset(pd.infer_freq(df.index)))
        df_reindexed = df.reindex(full_idx)
        if method == "ffill":
            return df_reindexed.ffill()
        elif method == "bfill":
            return df_reindexed.bfill()
        elif method == "interpolate":
            return df_reindexed.interpolate(method="linear")
        return df_reindexed.ffill()

    @staticmethod
    def remove_outliers(df: pd.DataFrame, z_threshold: float = 4.0) -> pd.DataFrame:
        if df is None or df.empty:
            return df
        clean = df.copy()
        for col in ["close", "volume"]:
            if col in clean.columns:
                z_scores = np.abs((clean[col] - clean[col].mean()) / clean[col].std().replace(0, np.nan))
                clean.loc[z_scores > z_threshold, col] = np.nan
                clean[col] = clean[col].fillna(method="ffill").fillna(method="bfill")
        return clean

    @staticmethod
    def is_data_fresh(df: pd.DataFrame, max_age_minutes: int = 60) -> tuple[bool, str]:
        if df is None or df.empty:
            return False, "No data"
        last_time = df.index[-1]
        if not isinstance(last_time, (datetime, pd.Timestamp)):
            return False, "Invalid timestamp index"
        last_dt = last_time if isinstance(last_time, datetime) else last_time.to_pydatetime()
        age_minutes = (datetime.now(UTC) - last_dt.replace(tzinfo=UTC)).total_seconds() / 60
        if age_minutes <= max_age_minutes:
            return True, f"Fresh ({age_minutes:.0f}m old)"
        return False, f"Stale ({age_minutes:.0f}m old)"

    def latest_report(self) -> DataQualityReport | None:
        if self.recent_checks:
            return self.recent_checks[-1]
        return None

    def summary(self) -> dict[str, Any]:
        total = len(self.recent_checks)
        usable = sum(1 for r in self.recent_checks if r.is_usable)
        avg_completeness = (
            sum(r.completeness_pct for r in self.recent_checks) / total
            if total > 0
            else 100.0
        )
        return {
            "checks_performed": total,
            "usable_datasets": usable,
            "avg_completeness_pct": round(avg_completeness, 2),
            "total_gaps_found": sum(r.gaps_found for r in self.recent_checks),
            "total_outliers": sum(r.outliers_detected for r in self.recent_checks),
        }
