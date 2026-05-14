from __future__ import annotations

import importlib.util
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger

TA_AVAILABLE = importlib.util.find_spec("ta") is not None


class TechnicalIndicatorCalculator:
    def __init__(self):
        self.cache: dict[str, Any] = {}

    def calculate_all(self, df: pd.DataFrame) -> dict[str, Any]:
        result = {}

        try:
            result.update(self._calculate_rsi(df))
            result.update(self._calculate_macd(df))
            result.update(self._calculate_moving_averages(df))
            result.update(self._calculate_bollinger_bands(df))
            result.update(self._calculate_atr(df))
            result.update(self._calculate_stochastic(df))
            result.update(self._calculate_adx(df))
            result.update(self._calculate_ichimoku(df))
            result.update(self._calculate_pivot_points(df))
            result.update(self._calculate_support_resistance(df))
            result.update(self._calculate_volume_indicators(df))
            result.update(self._calculate_market_structure(df))
            result.update(self._calculate_volatility_indicators(df))

            if TA_AVAILABLE:
                result.update(self._calculate_ta_library(df))

            result["signals"] = self._generate_indicator_signals(result)
            result["summary"] = self._generate_summary(result)

        except Exception as e:
            logger.error(f"Indicator calculation error: {e}")

        return result

    def _calculate_rsi(self, df: pd.DataFrame, period: int = 14) -> dict[str, Any]:
        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0.0)
        loss = (-delta.where(delta < 0, 0.0))
        avg_gain = gain.rolling(period).mean()
        avg_loss = loss.rolling(period).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))

        current_rsi = rsi.iloc[-1] if not rsi.empty else 50.0

        signal = "neutral"
        if current_rsi > 70:
            signal = "sell"
        elif current_rsi < 30:
            signal = "buy"

        return {
            "rsi": float(current_rsi) if not np.isnan(current_rsi) else 50.0,
            "rsi_signal": signal,
            "rsi_period": period,
            "rsi_oversold": current_rsi < 30,
            "rsi_overbought": current_rsi > 70,
            "rsi_divergence": self._detect_rsi_divergence(df, rsi),
        }

    def _calculate_macd(self, df: pd.DataFrame) -> dict[str, Any]:
        ema_12 = df["close"].ewm(span=12).mean()
        ema_26 = df["close"].ewm(span=26).mean()
        macd_line = ema_12 - ema_26
        signal_line = macd_line.ewm(span=9).mean()
        histogram = macd_line - signal_line

        current_macd = macd_line.iloc[-1] if not macd_line.empty else 0.0
        current_signal = signal_line.iloc[-1] if not signal_line.empty else 0.0
        current_hist = histogram.iloc[-1] if not histogram.empty else 0.0

        signal = "neutral"
        if current_macd > current_signal:
            signal = "buy"
        elif current_macd < current_signal:
            signal = "sell"

        histogram_signal = "neutral"
        if len(histogram) >= 2:
            if histogram.iloc[-1] > 0 and histogram.iloc[-2] <= 0:
                histogram_signal = "buy"
            elif histogram.iloc[-1] < 0 and histogram.iloc[-2] >= 0:
                histogram_signal = "sell"

        return {
            "macd": float(current_macd) if not np.isnan(current_macd) else 0.0,
            "macd_signal": float(current_signal) if not np.isnan(current_signal) else 0.0,
            "macd_histogram": float(current_hist) if not np.isnan(current_hist) else 0.0,
            "macd_direction": signal,
            "macd_histogram_signal": histogram_signal,
        }

    def _calculate_moving_averages(self, df: pd.DataFrame) -> dict[str, Any]:
        result = {}
        periods = [10, 20, 50, 100, 200]

        for period in periods:
            sma = df["close"].rolling(period).mean()
            ema = df["close"].ewm(span=period).mean()

            if not sma.empty:
                result[f"sma_{period}"] = float(sma.iloc[-1]) if not np.isnan(sma.iloc[-1]) else 0.0
                result[f"ema_{period}"] = float(ema.iloc[-1]) if not np.isnan(ema.iloc[-1]) else 0.0

        # Trend signals
        current_price = df["close"].iloc[-1]

        sma_signals = []
        for period in [20, 50, 100, 200]:
            sma_val = result.get(f"sma_{period}", 0)
            if sma_val and current_price > sma_val:
                sma_signals.append("bullish")
            elif sma_val:
                sma_signals.append("bearish")

        # EMA cross
        ema_fast = df["close"].ewm(span=9).mean()
        ema_slow = df["close"].ewm(span=21).mean()

        cross_signal = "neutral"
        if not ema_fast.empty and not ema_slow.empty:
            if ema_fast.iloc[-1] > ema_slow.iloc[-1]:
                cross_signal = "buy"
            else:
                cross_signal = "sell"

        result["ema_9"] = float(ema_fast.iloc[-1]) if not ema_fast.empty else 0.0
        result["ema_21"] = float(ema_slow.iloc[-1]) if not ema_slow.empty else 0.0
        result["ema_signal"] = cross_signal
        result["sma_trend"] = max(set(sma_signals), key=sma_signals.count) if sma_signals else "neutral"

        # Moving average convergence
        ma_short = df["close"].rolling(20).mean()
        ma_long = df["close"].rolling(100).mean()
        result["ma_convergence"] = float((ma_short.iloc[-1] - ma_long.iloc[-1]) / ma_long.iloc[-1]) \
            if ma_long.iloc[-1] != 0 else 0.0

        return result

    def _calculate_bollinger_bands(self, df: pd.DataFrame) -> dict[str, Any]:
        period = 20
        std_dev = 2
        mid = df["close"].rolling(period).mean()
        std = df["close"].rolling(period).std()
        upper = mid + std_dev * std
        lower = mid - std_dev * std

        current_price = df["close"].iloc[-1]
        bb_position = (current_price - lower.iloc[-1]) / (upper.iloc[-1] - lower.iloc[-1]) \
            if upper.iloc[-1] != lower.iloc[-1] else 0.5
        bb_width = (upper.iloc[-1] - lower.iloc[-1]) / mid.iloc[-1] if mid.iloc[-1] != 0 else 0

        signal = "neutral"
        if current_price > upper.iloc[-1]:
            signal = "sell"
        elif current_price < lower.iloc[-1]:
            signal = "buy"

        squeeze = False
        if len(df) > 20:
            recent_width = bb_width
            hist_width = (df["high"].rolling(20).max() - df["low"].rolling(20).min()) / df["close"].rolling(20).mean()
            if len(hist_width) > 20:
                avg_width = hist_width.iloc[-20:].mean()
                squeeze = recent_width < avg_width * 0.8

        return {
            "bb_upper": float(upper.iloc[-1]),
            "bb_mid": float(mid.iloc[-1]),
            "bb_lower": float(lower.iloc[-1]),
            "bb_position": float(np.clip(bb_position, 0, 1)),
            "bb_width": float(bb_width),
            "bb_signal": signal,
            "bb_squeeze": squeeze,
        }

    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> dict[str, Any]:
        tr = pd.concat([
            df["high"] - df["low"],
            abs(df["high"] - df["close"].shift(1)),
            abs(df["low"] - df["close"].shift(1)),
        ], axis=1).max(axis=1)
        atr = tr.rolling(period).mean()

        atr_value = atr.iloc[-1] if not atr.empty else 0.0
        atr_pct = atr_value / df["close"].iloc[-1] if df["close"].iloc[-1] != 0 else 0.0

        return {
            "atr": float(atr_value) if not np.isnan(atr_value) else 0.0,
            "atr_pct": float(atr_pct) if not np.isnan(atr_pct) else 0.0,
            "atr_period": period,
        }

    def _calculate_stochastic(self, df: pd.DataFrame, k_period: int = 14, d_period: int = 3) -> dict[str, Any]:
        low_min = df["low"].rolling(k_period).min()
        high_max = df["high"].rolling(k_period).max()
        k = 100 * ((df["close"] - low_min) / (high_max - low_min + 1e-10))
        d = k.rolling(d_period).mean()

        current_k = k.iloc[-1] if not k.empty else 50.0
        current_d = d.iloc[-1] if not d.empty else 50.0

        signal = "neutral"
        if current_k > 80 and current_d > 80:
            signal = "sell"
        elif current_k < 20 and current_d < 20:
            signal = "buy"

        return {
            "stoch_k": float(current_k) if not np.isnan(current_k) else 50.0,
            "stoch_d": float(current_d) if not np.isnan(current_d) else 50.0,
            "stoch_signal": signal,
        }

    def _calculate_adx(self, df: pd.DataFrame, period: int = 14) -> dict[str, Any]:
        high, low, close = df["high"], df["low"], df["close"]

        up_move = high.diff()
        down_move = low.diff()

        plus_dm = ((up_move > down_move) & (up_move > 0)).astype(float) * up_move
        minus_dm = ((down_move > up_move) & (down_move > 0)).astype(float) * down_move

        tr = pd.concat([
            high - low,
            abs(high - close.shift(1)),
            abs(low - close.shift(1)),
        ], axis=1).max(axis=1)

        atr = tr.rolling(period).mean()
        plus_di = 100 * (plus_dm.rolling(period).mean() / atr.replace(0, np.nan))
        minus_di = 100 * (minus_dm.rolling(period).mean() / atr.replace(0, np.nan))
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di + 1e-10)
        adx = dx.rolling(period).mean()

        current_adx = adx.iloc[-1] if not adx.empty else 0.0

        signal = "neutral"
        if current_adx > 25:
            if plus_di.iloc[-1] > minus_di.iloc[-1]:
                signal = "buy"
            else:
                signal = "sell"

        return {
            "adx": float(current_adx) if not np.isnan(current_adx) else 0.0,
            "plus_di": float(plus_di.iloc[-1]) if not plus_di.empty else 0.0,
            "minus_di": float(minus_di.iloc[-1]) if not minus_di.empty else 0.0,
            "adx_signal": signal,
            "trend_strength": "strong" if current_adx > 25 else "weak",
        }

    def _calculate_ichimoku(self, df: pd.DataFrame) -> dict[str, Any]:
        high_9 = df["high"].rolling(9).max()
        low_9 = df["low"].rolling(9).min()
        tenkan_sen = (high_9 + low_9) / 2

        high_26 = df["high"].rolling(26).max()
        low_26 = df["low"].rolling(26).min()
        kijun_sen = (high_26 + low_26) / 2

        senkou_a = ((tenkan_sen + kijun_sen) / 2).shift(26)

        high_52 = df["high"].rolling(52).max()
        low_52 = df["low"].rolling(52).min()
        senkou_b = ((high_52 + low_52) / 2).shift(26)

        current_price = df["close"].iloc[-1]
        cloud_top = max(senkou_a.iloc[-1], senkou_b.iloc[-1]) if not senkou_a.empty and not senkou_b.empty else 0
        cloud_bottom = min(senkou_a.iloc[-1], senkou_b.iloc[-1]) if not senkou_a.empty and not senkou_b.empty else 0

        signal = "neutral"
        if current_price > cloud_top:
            signal = "buy"
        elif current_price < cloud_bottom:
            signal = "sell"

        return {
            "tenkan_sen": float(tenkan_sen.iloc[-1]) if not tenkan_sen.empty else 0.0,
            "kijun_sen": float(kijun_sen.iloc[-1]) if not kijun_sen.empty else 0.0,
            "senkou_a": float(senkou_a.iloc[-1]) if not senkou_a.empty else 0.0,
            "senkou_b": float(senkou_b.iloc[-1]) if not senkou_b.empty else 0.0,
            "ichimoku_signal": signal,
            "cloud_top": float(cloud_top),
            "cloud_bottom": float(cloud_bottom),
        }

    def _calculate_pivot_points(self, df: pd.DataFrame) -> dict[str, Any]:
        if len(df) < 2:
            return {}

        prev = df.iloc[-2]
        high, low, close = prev["high"], prev["low"], prev["close"]

        pivot = (high + low + close) / 3
        r1 = 2 * pivot - low
        r2 = pivot + (high - low)
        r3 = high + 2 * (pivot - low)
        s1 = 2 * pivot - high
        s2 = pivot - (high - low)
        s3 = low - 2 * (high - pivot)

        current_price = df["close"].iloc[-1]

        if current_price > r1:
            resistance_level = "R2"
        elif current_price > pivot:
            resistance_level = "R1"
        elif current_price < s1:
            resistance_level = "S2"
        else:
            resistance_level = "S1"

        return {
            "pivot": float(pivot),
            "r1": float(r1), "r2": float(r2), "r3": float(r3),
            "s1": float(s1), "s2": float(s2), "s3": float(s3),
            "current_level": resistance_level,
        }

    def _calculate_support_resistance(self, df: pd.DataFrame) -> dict[str, Any]:
        levels = []
        for period in [20, 50, 100, 200]:
            if len(df) >= period:
                high = df["high"].tail(period).max()
                low = df["low"].tail(period).min()
                levels.append({"type": "resistance", "level": float(high), "period": period})
                levels.append({"type": "support", "level": float(low), "period": period})

        current_price = df["close"].iloc[-1]
        nearest_support = None
        nearest_resistance = None

        for level in levels:
            if level["type"] == "resistance" and level["level"] > current_price:
                if nearest_resistance is None or level["level"] < nearest_resistance:
                    nearest_resistance = level["level"]
            elif level["type"] == "support" and level["level"] < current_price:
                if nearest_support is None or level["level"] > nearest_support:
                    nearest_support = level["level"]

        return {
            "support_levels": levels[:4],
            "resistance_levels": levels[:4],
            "nearest_support": nearest_support,
            "nearest_resistance": nearest_resistance,
            "price_position": (current_price - nearest_support) / (nearest_resistance - nearest_support + 1e-10)
            if nearest_support and nearest_resistance else 0.5,
        }

    def _calculate_volume_indicators(self, df: pd.DataFrame) -> dict[str, Any]:
        if "volume" not in df.columns or df["volume"].sum() == 0:
            return {}

        obv = (df["volume"] * (~df["close"].diff().le(0) * 2 - 1)).cumsum()
        volume_sma = df["volume"].rolling(20).mean()
        volume_ratio = df["volume"].iloc[-1] / volume_sma.iloc[-1] if volume_sma.iloc[-1] != 0 else 1.0

        return {
            "obv": float(obv.iloc[-1]) if not obv.empty else 0.0,
            "volume_sma": float(volume_sma.iloc[-1]) if not volume_sma.empty else 0.0,
            "volume_ratio": float(volume_ratio) if not np.isnan(volume_ratio) else 1.0,
            "volume_signal": "high" if volume_ratio > 1.5 else "low" if volume_ratio < 0.5 else "normal",
        }

    def _calculate_market_structure(self, df: pd.DataFrame) -> dict[str, Any]:
        if len(df) < 20:
            return {}

        highs = df["high"].values
        lows = df["low"].values

        higher_highs = 0
        lower_lows = 0
        for i in range(-10, 0, 1):
            if len(df) + i - 1 >= 0:
                if highs[i] > highs[i - 1] if i > -10 else False:
                    higher_highs += 1
                if lows[i] < lows[i - 1] if i > -10 else False:
                    lower_lows += 1

        structure = "ranging"
        if higher_highs >= 7 and lower_lows < 3:
            structure = "uptrend"
        elif lower_lows >= 7 and higher_highs < 3:
            structure = "downtrend"

        return {
            "market_structure": structure,
            "higher_highs_count": higher_highs,
            "lower_lows_count": lower_lows,
        }

    def _calculate_volatility_indicators(self, df: pd.DataFrame) -> dict[str, Any]:
        returns = df["close"].pct_change().dropna()

        hist_vol_10 = returns.tail(10).std() * np.sqrt(10)
        hist_vol_20 = returns.tail(20).std() * np.sqrt(20)
        hist_vol_50 = returns.tail(50).std() * np.sqrt(50) if len(returns) >= 50 else hist_vol_20

        return {
            "volatility_10": float(hist_vol_10),
            "volatility_20": float(hist_vol_20),
            "volatility_50": float(hist_vol_50),
            "volatility_ratio": float(hist_vol_10 / hist_vol_50) if hist_vol_50 != 0 else 1.0,
        }

    def _calculate_ta_library(self, df: pd.DataFrame) -> dict[str, Any]:
        result = {}
        try:
            if not TA_AVAILABLE:
                return result

            # The ta library expects specific column names
            # Add more TA library indicators here if available
            # result["volume_profile"] = ...

            return result
        except Exception:
            return result

    def _detect_rsi_divergence(self, df: pd.DataFrame, rsi: pd.Series) -> str:
        if len(df) < 20 or len(rsi) < 20:
            return "none"

        price_high_20 = df["high"].tail(20).max()
        price_low_20 = df["low"].tail(20).min()
        rsi_high_20 = rsi.tail(20).max()
        rsi_low_20 = rsi.tail(20).min()

        current_price = df["close"].iloc[-1]
        current_rsi = rsi.iloc[-1]

        # Bearish divergence: price makes higher high, RSI makes lower high
        if current_price >= price_high_20 * 0.99 and current_rsi < rsi_high_20 * 0.9:
            return "bearish"

        # Bullish divergence: price makes lower low, RSI makes higher low
        if current_price <= price_low_20 * 1.01 and current_rsi > rsi_low_20 * 1.1:
            return "bullish"

        return "none"

    def _generate_indicator_signals(self, indicators: dict[str, Any]) -> dict[str, str]:
        signals = {}
        signal_map = {
            "rsi_signal": "RSI",
            "macd_direction": "MACD",
            "ema_signal": "EMA Cross",
            "bb_signal": "Bollinger Bands",
            "stoch_signal": "Stochastic",
            "adx_signal": "ADX",
            "ichimoku_signal": "Ichimoku",
        }

        for key, name in signal_map.items():
            if key in indicators:
                signals[name] = indicators[key]

        return signals

    def _generate_summary(self, indicators: dict[str, Any]) -> dict[str, Any]:
        bullish_count = 0
        bearish_count = 0

        signal_keys = ["rsi_signal", "macd_direction", "macd_histogram_signal",
                        "ema_signal", "bb_signal", "stoch_signal", "adx_signal", "ichimoku_signal"]

        for key in signal_keys:
            if key in indicators:
                if indicators[key] == "buy":
                    bullish_count += 1
                elif indicators[key] == "sell":
                    bearish_count += 1

        total = bullish_count + bearish_count
        bias = (bullish_count - bearish_count) / total if total > 0 else 0

        return {
            "bullish_count": bullish_count,
            "bearish_count": bearish_count,
            "total_signals": total,
            "bias": float(bias),
            "overall_signal": "buy" if bias > 0.3 else "sell" if bias < -0.3 else "neutral",
            "strength": "strong" if abs(bias) > 0.6 else "moderate" if abs(bias) > 0.3 else "weak",
        }
