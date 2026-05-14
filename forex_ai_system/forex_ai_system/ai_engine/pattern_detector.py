from __future__ import annotations

from typing import Any

import pandas as pd
from loguru import logger


class PatternDetector:
    def __init__(self):
        self.min_pattern_strength = 0.3

    def detect_all(self, df: pd.DataFrame) -> list[dict[str, Any]]:
        patterns = []
        detectors = [
            self._detect_doji,
            self._detect_hammer,
            self._detect_engulfing,
            self._detect_morning_star,
            self._detect_evening_star,
            self._detect_piercing_line,
            self._detect_dark_cloud_cover,
            self._detect_three_white_soldiers,
            self._detect_three_black_crows,
            self._detect_harami,
            self._detect_abandoned_baby,
        ]

        for detector in detectors:
            try:
                pattern = detector(df)
                if pattern and pattern.get("strength", 0) >= self.min_pattern_strength:
                    patterns.append(pattern)
            except Exception as e:
                logger.debug(f"Pattern detection error: {e}")

        return patterns

    def _get_candle(self, df: pd.DataFrame, idx: int = -1) -> dict[str, float] | None:
        if len(df) < abs(idx):
            return None
        row = df.iloc[idx]
        return {
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row.get("volume", 0)),
        }

    def _body_size(self, candle: dict[str, float]) -> float:
        return abs(candle["close"] - candle["open"])

    def _upper_wick(self, candle: dict[str, float]) -> float:
        return candle["high"] - max(candle["open"], candle["close"])

    def _lower_wick(self, candle: dict[str, float]) -> float:
        return min(candle["open"], candle["close"]) - candle["low"]

    def _total_range(self, candle: dict[str, float]) -> float:
        return candle["high"] - candle["low"]

    def _is_bullish(self, candle: dict[str, float]) -> bool:
        return candle["close"] > candle["open"]

    def _is_bearish(self, candle: dict[str, float]) -> bool:
        return candle["close"] < candle["open"]

    def _detect_doji(self, df: pd.DataFrame) -> dict[str, Any] | None:
        candle = self._get_candle(df)
        if not candle:
            return None

        body = self._body_size(candle)
        total = self._total_range(candle)
        if total == 0:
            return None

        doji_ratio = body / total
        if doji_ratio < 0.1:
            return {
                "pattern_name": "Doji",
                "pattern_type": "reversal",
                "direction": "neutral",
                "strength": 1.0 - (doji_ratio * 10),
                "reliability": 0.5,
                "description": "Indecision candle, potential reversal",
            }
        return None

    def _detect_hammer(self, df: pd.DataFrame) -> dict[str, Any] | None:
        candle = self._get_candle(df)
        if not candle:
            return None

        body = self._body_size(candle)
        lower_wick = self._lower_wick(candle)
        upper_wick = self._upper_wick(candle)

        if body == 0:
            return None

        if lower_wick >= 2 * body and upper_wick <= body * 0.3:
            return {
                "pattern_name": "Hammer",
                "pattern_type": "reversal",
                "direction": "buy",
                "strength": min(1.0, lower_wick / body * 0.3),
                "reliability": 0.65,
                "description": "Bullish reversal pattern at support levels",
            }
        return None

    def _detect_engulfing(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 2:
            return None

        prev = self._get_candle(df, -2)
        curr = self._get_candle(df, -1)
        if not prev or not curr:
            return None

        prev_body = self._body_size(prev)
        curr_body = self._body_size(curr)

        if prev_body == 0:
            return None

        if self._is_bearish(prev) and self._is_bullish(curr):
            if curr["open"] < prev["close"] and curr["close"] > prev["open"]:
                strength = min(1.0, curr_body / prev_body * 0.5)
                return {
                    "pattern_name": "Bullish Engulfing",
                    "pattern_type": "reversal",
                    "direction": "buy",
                    "strength": strength,
                    "reliability": 0.75,
                    "description": "Strong bullish reversal pattern",
                }

        if self._is_bullish(prev) and self._is_bearish(curr):
            if curr["open"] > prev["close"] and curr["close"] < prev["open"]:
                strength = min(1.0, curr_body / prev_body * 0.5)
                return {
                    "pattern_name": "Bearish Engulfing",
                    "pattern_type": "reversal",
                    "direction": "sell",
                    "strength": strength,
                    "reliability": 0.75,
                    "description": "Strong bearish reversal pattern",
                }
        return None

    def _detect_morning_star(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 3:
            return None

        c1 = self._get_candle(df, -3)
        c2 = self._get_candle(df, -2)
        c3 = self._get_candle(df, -1)
        if not c1 or not c2 or not c3:
            return None

        if (self._is_bearish(c1) and
                self._body_size(c2) < self._body_size(c1) * 0.3 and
                self._is_bullish(c3) and
                c3["close"] > (c1["open"] + c1["close"]) / 2):
            return {
                "pattern_name": "Morning Star",
                "pattern_type": "reversal",
                "direction": "buy",
                "strength": 0.85,
                "reliability": 0.85,
                "description": "Strong bullish reversal pattern at bottom",
            }
        return None

    def _detect_evening_star(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 3:
            return None

        c1 = self._get_candle(df, -3)
        c2 = self._get_candle(df, -2)
        c3 = self._get_candle(df, -1)
        if not c1 or not c2 or not c3:
            return None

        if (self._is_bullish(c1) and
                self._body_size(c2) < self._body_size(c1) * 0.3 and
                self._is_bearish(c3) and
                c3["close"] < (c1["open"] + c1["close"]) / 2):
            return {
                "pattern_name": "Evening Star",
                "pattern_type": "reversal",
                "direction": "sell",
                "strength": 0.85,
                "reliability": 0.85,
                "description": "Strong bearish reversal pattern at top",
            }
        return None

    def _detect_piercing_line(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 2:
            return None

        prev = self._get_candle(df, -2)
        curr = self._get_candle(df, -1)
        if not prev or not curr:
            return None

        if (self._is_bearish(prev) and self._is_bullish(curr) and
                curr["open"] < prev["close"] and
                curr["close"] > (prev["open"] + prev["close"]) / 2):
            return {
                "pattern_name": "Piercing Line",
                "pattern_type": "reversal",
                "direction": "buy",
                "strength": 0.7,
                "reliability": 0.7,
                "description": "Bullish reversal pattern",
            }
        return None

    def _detect_dark_cloud_cover(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 2:
            return None

        prev = self._get_candle(df, -2)
        curr = self._get_candle(df, -1)
        if not prev or not curr:
            return None

        if (self._is_bullish(prev) and self._is_bearish(curr) and
                curr["open"] > prev["close"] and
                curr["close"] < (prev["open"] + prev["close"]) / 2):
            return {
                "pattern_name": "Dark Cloud Cover",
                "pattern_type": "reversal",
                "direction": "sell",
                "strength": 0.7,
                "reliability": 0.7,
                "description": "Bearish reversal pattern",
            }
        return None

    def _detect_three_white_soldiers(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 3:
            return None

        patterns_found = 0
        for i in range(-3, 0):
            c = self._get_candle(df, i)
            if not c or not self._is_bullish(c):
                return None
            if i < -1:
                prev = self._get_candle(df, i - 1)
                if prev and c["open"] > prev["open"] and c["close"] > prev["close"]:
                    patterns_found += 1

        if patterns_found >= 2:
            return {
                "pattern_name": "Three White Soldiers",
                "pattern_type": "continuation",
                "direction": "buy",
                "strength": 0.8,
                "reliability": 0.8,
                "description": "Strong bullish continuation pattern",
            }
        return None

    def _detect_three_black_crows(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 3:
            return None

        patterns_found = 0
        for i in range(-3, 0):
            c = self._get_candle(df, i)
            if not c or not self._is_bearish(c):
                return None
            if i < -1:
                prev = self._get_candle(df, i - 1)
                if prev and c["open"] < prev["open"] and c["close"] < prev["close"]:
                    patterns_found += 1

        if patterns_found >= 2:
            return {
                "pattern_name": "Three Black Crows",
                "pattern_type": "continuation",
                "direction": "sell",
                "strength": 0.8,
                "reliability": 0.8,
                "description": "Strong bearish continuation pattern",
            }
        return None

    def _detect_harami(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 2:
            return None

        prev = self._get_candle(df, -2)
        curr = self._get_candle(df, -1)
        if not prev or not curr:
            return None

        prev_body = self._body_size(prev)
        if prev_body == 0:
            return None

        if self._body_size(curr) < prev_body * 0.5:
            if self._is_bullish(prev):
                direction = "sell"
                desc = "Bearish harami, potential trend reversal"
            else:
                direction = "buy"
                desc = "Bullish harami, potential trend reversal"

            return {
                "pattern_name": "Harami",
                "pattern_type": "reversal",
                "direction": direction,
                "strength": 0.5,
                "reliability": 0.55,
                "description": desc,
            }
        return None

    def _detect_abandoned_baby(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < 3:
            return None

        c1 = self._get_candle(df, -3)
        c2 = self._get_candle(df, -2)
        c3 = self._get_candle(df, -1)
        if not c1 or not c2 or not c3:
            return None

        if (self._is_bullish(c1) and
                self._body_size(c2) < self._body_size(c1) * 0.2 and
                c2["low"] > c1["high"] and
                self._is_bearish(c3) and
                c3["close"] < c1["open"]):
            return {
                "pattern_name": "Abandoned Baby (Bearish)",
                "pattern_type": "reversal",
                "direction": "sell",
                "strength": 0.9,
                "reliability": 0.85,
                "description": "Rare and reliable bearish reversal pattern",
            }

        if (self._is_bearish(c1) and
                self._body_size(c2) < self._body_size(c1) * 0.2 and
                c2["high"] < c1["low"] and
                self._is_bullish(c3) and
                c3["close"] > c1["open"]):
            return {
                "pattern_name": "Abandoned Baby (Bullish)",
                "pattern_type": "reversal",
                "direction": "buy",
                "strength": 0.9,
                "reliability": 0.85,
                "description": "Rare and reliable bullish reversal pattern",
            }
        return None
