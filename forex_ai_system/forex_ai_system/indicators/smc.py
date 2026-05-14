from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


class SmartMoneyConcepts:
    def __init__(self):
        self.swing_lookback = 5
        self.order_block_lookback = 10
        self.fvg_threshold = 0.0001

    def analyze(self, df: pd.DataFrame) -> dict[str, Any]:
        if len(df) < 50:
            return {"error": "Insufficient data for SMC analysis"}

        result = {}
        result["market_structure"] = self._analyze_market_structure(df)
        result["order_blocks"] = self._find_order_blocks(df)
        result["fair_value_gaps"] = self._find_fvg(df)
        result["liquidity_zones"] = self._find_liquidity_zones(df)
        result["break_of_structure"] = self._detect_bos(df)
        result["change_of_character"] = self._detect_choch(df)
        result["supply_demand_zones"] = self._find_supply_demand(df)

        return result

    def _analyze_market_structure(self, df: pd.DataFrame) -> dict[str, Any]:
        highs = df["high"].values
        lows = df["low"].values

        swing_highs = self._find_swing_highs(highs)
        swing_lows = self._find_swing_lows(lows)

        structure = "ranging"
        if len(swing_highs) >= 2 and len(swing_lows) >= 2:
            if swing_highs[-1] > swing_highs[-2] and swing_lows[-1] > swing_lows[-2]:
                structure = "uptrend"
            elif swing_highs[-1] < swing_highs[-2] and swing_lows[-1] < swing_lows[-2]:
                structure = "downtrend"

        return {
            "structure": structure,
            "swing_highs": [float(h) for h in swing_highs[-5:]],
            "swing_lows": [float(x) for x in swing_lows[-5:]],
            "last_swing_high": float(swing_highs[-1]) if swing_highs else None,
            "last_swing_low": float(swing_lows[-1]) if swing_lows else None,
        }

    def _find_swing_highs(self, highs: np.ndarray) -> list[float]:
        swings = []
        lb = self.swing_lookback
        for i in range(lb, len(highs) - lb):
            if all(highs[i] >= highs[i - j] for j in range(1, lb + 1)) and \
               all(highs[i] >= highs[i + j] for j in range(1, lb + 1)):
                swings.append(highs[i])
        return swings

    def _find_swing_lows(self, lows: np.ndarray) -> list[float]:
        swings = []
        lb = self.swing_lookback
        for i in range(lb, len(lows) - lb):
            if all(lows[i] <= lows[i - j] for j in range(1, lb + 1)) and \
               all(lows[i] <= lows[i + j] for j in range(1, lb + 1)):
                swings.append(lows[i])
        return swings

    def _find_order_blocks(self, df: pd.DataFrame) -> list[dict[str, Any]]:
        blocks = []
        for i in range(2, min(self.order_block_lookback * 3, len(df) - 1)):
            prev = df.iloc[i - 1]
            curr = df.iloc[i]

            # Bullish order block (bearish candle before big bullish move)
            if curr["close"] > curr["open"] and prev["close"] < prev["open"]:
                if curr["close"] > prev["high"]:  # Break of structure
                    blocks.append({
                        "type": "bullish",
                        "top": float(prev["high"]),
                        "bottom": float(prev["low"]),
                        "mitigated": curr["low"] <= prev["high"],
                        "strength": "strong" if (curr["close"] - prev["high"]) / prev["high"] > 0.002 else "moderate",
                    })

            # Bearish order block (bullish candle before big bearish move)
            if curr["close"] < curr["open"] and prev["close"] > prev["open"]:
                if curr["close"] < prev["low"]:  # Break of structure
                    blocks.append({
                        "type": "bearish",
                        "top": float(prev["high"]),
                        "bottom": float(prev["low"]),
                        "mitigated": curr["high"] >= prev["low"],
                        "strength": "strong" if (prev["low"] - curr["close"]) / prev["low"] > 0.002 else "moderate",
                    })

        return blocks[-10:] if len(blocks) > 10 else blocks

    def _find_fvg(self, df: pd.DataFrame) -> list[dict[str, Any]]:
        gaps = []
        for i in range(1, min(50, len(df) - 1)):
            prev = df.iloc[i - 1]
            curr = df.iloc[i]

            # Bullish FVG
            if curr["low"] > prev["high"] and (curr["low"] - prev["high"]) > self.fvg_threshold:
                gaps.append({
                    "type": "bullish",
                    "top": float(curr["low"]),
                    "bottom": float(prev["high"]),
                    "gap_size": float(curr["low"] - prev["high"]),
                    "filled": curr["close"] <= curr["low"],
                })

            # Bearish FVG
            if prev["low"] > curr["high"] and (prev["low"] - curr["high"]) > self.fvg_threshold:
                gaps.append({
                    "type": "bearish",
                    "top": float(prev["low"]),
                    "bottom": float(curr["high"]),
                    "gap_size": float(prev["low"] - curr["high"]),
                    "filled": curr["close"] >= curr["high"],
                })

        return gaps[-10:] if len(gaps) > 10 else gaps

    def _find_liquidity_zones(self, df: pd.DataFrame) -> dict[str, Any]:
        if len(df) < 50:
            return {"above": None, "below": None}

        recent_highs = df["high"].tail(20).values
        recent_lows = df["low"].tail(20).values
        current_price = df["close"].iloc[-1]

        # Zone above = recent swing high area
        zone_above = float(np.percentile(recent_highs, 80))
        # Zone below = recent swing low area
        zone_below = float(np.percentile(recent_lows, 20))

        return {
            "above": zone_above if zone_above > current_price else None,
            "below": zone_below if zone_below < current_price else None,
            "distance_above_pct": float((zone_above - current_price) / current_price * 100) if zone_above > current_price else 0,
            "distance_below_pct": float((current_price - zone_below) / current_price * 100) if zone_below < current_price else 0,
        }

    def _detect_bos(self, df: pd.DataFrame) -> dict[str, Any]:
        if len(df) < 30:
            return {"detected": False}

        last_20_high = df["high"].tail(20).max()
        last_20_low = df["low"].tail(20).min()
        current_high = df["high"].iloc[-1]
        current_low = df["low"].iloc[-1]

        bos_detected = False
        direction = None

        # Bullish BOS: price breaks above recent high
        if current_high > last_20_high:
            bos_detected = True
            direction = "bullish"

        # Bearish BOS: price breaks below recent low
        if current_low < last_20_low:
            bos_detected = True
            direction = "bearish"

        return {
            "detected": bos_detected,
            "direction": direction,
            "level_broken": float(last_20_high) if direction == "bullish" else float(last_20_low),
            "current_price": float(df["close"].iloc[-1]),
        }

    def _detect_choch(self, df: pd.DataFrame) -> dict[str, Any]:
        if len(df) < 30:
            return {"detected": False}

        # Detect Change of Character (market structure shift)
        last_10_highs = df["high"].tail(10).values
        last_10_lows = df["low"].tail(10).values
        prev_10_highs = df["high"].tail(20).head(10).values
        prev_10_lows = df["low"].tail(20).head(10).values

        recent_trend_up = np.mean(last_10_highs) > np.mean(prev_10_highs)
        recent_trend_down = np.mean(last_10_lows) < np.mean(prev_10_lows)

        detected = False
        direction = None

        if recent_trend_up and last_10_lows[-1] < np.min(prev_10_lows):
            detected = True
            direction = "bearish_choch"
        elif recent_trend_down and last_10_highs[-1] > np.max(prev_10_highs):
            detected = True
            direction = "bullish_choch"

        return {
            "detected": detected,
            "direction": direction,
        }

    def _find_supply_demand(self, df: pd.DataFrame) -> dict[str, Any]:
        if len(df) < 30:
            return {"demand_zones": [], "supply_zones": []}

        demand_zones = []
        supply_zones = []

        for i in range(5, min(50, len(df) - 5)):
            base = df.iloc[i]
            left = df.iloc[i - 5:i]
            right = df.iloc[i + 1:i + 6]

            base_high = base["high"]
            base_low = base["low"]

            # Demand zone (base where price went up after)
            if all(base_low <= left["low"].min()) and all(right["close"].mean() > base["close"]):
                demand_zones.append({
                    "top": float(base_high),
                    "bottom": float(base_low),
                    "strength": min(1.0, len(right[right["close"] > base["close"]]) / 5),
                })

            # Supply zone (base where price went down after)
            if all(base_high >= left["high"].max()) and all(right["close"].mean() < base["close"]):
                supply_zones.append({
                    "top": float(base_high),
                    "bottom": float(base_low),
                    "strength": min(1.0, len(right[right["close"] < base["close"]]) / 5),
                })

        return {
            "demand_zones": demand_zones[-3:] if demand_zones else [],
            "supply_zones": supply_zones[-3:] if supply_zones else [],
        }
