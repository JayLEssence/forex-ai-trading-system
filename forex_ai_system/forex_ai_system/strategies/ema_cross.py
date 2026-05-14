from __future__ import annotations

from typing import Any

import pandas as pd


class EMACrossStrategy:
    def __init__(self, fast_period: int = 9, slow_period: int = 21):
        self.fast_period = fast_period
        self.slow_period = slow_period

    def generate_signal(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if len(df) < self.slow_period:
            return None

        ema_fast = df["close"].ewm(span=self.fast_period).mean()
        ema_slow = df["close"].ewm(span=self.slow_period).mean()

        current_fast = ema_fast.iloc[-1]
        current_slow = ema_slow.iloc[-1]
        prev_fast = ema_fast.iloc[-2]
        prev_slow = ema_slow.iloc[-2]

        if prev_fast <= prev_slow and current_fast > current_slow:
            return {
                "action": "buy",
                "confidence": 0.65,
                "reason": f"EMA {self.fast_period} crossed above EMA {self.slow_period}",
            }
        elif prev_fast >= prev_slow and current_fast < current_slow:
            return {
                "action": "sell",
                "confidence": 0.65,
                "reason": f"EMA {self.fast_period} crossed below EMA {self.slow_period}",
            }

        return {"action": "hold", "confidence": 0.0, "reason": "No cross detected"}

    def get_stop_loss(self, df: pd.DataFrame, direction: str) -> float:
        if direction == "buy":
            return df["low"].tail(10).min()
        return df["high"].tail(10).max()

    def get_take_profit(self, df: pd.DataFrame, entry: float, direction: str) -> float:
        atr = (df["high"] - df["low"]).rolling(14).mean().iloc[-1]
        if direction == "buy":
            return entry + (atr * 2)
        return entry - (atr * 2)
