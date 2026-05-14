from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd
from loguru import logger

from forex_ai_system.analytics.metrics_calculator import MetricsCalculator
from forex_ai_system.config import get_settings
from forex_ai_system.database.repositories.validation_repository import ValidationRepository
from forex_ai_system.market_data import DataProviderFactory

settings = get_settings()

EVALUATION_INTERVALS_MINUTES = [15, 30, 60, 240]


class LiveValidationEngine:
    def __init__(self):
        self.repo = ValidationRepository()
        self.metrics = MetricsCalculator()
        self.data_provider = DataProviderFactory.create_provider()
        self._captured_count = 0

    async def capture_signal(self, signal_result: Any, symbol: str = "", timeframe: str = "") -> str | None:
        try:
            signal_uuid = str(uuid.uuid4())
            signal_data = {
                "signal_uuid": signal_uuid,
                "symbol": symbol or getattr(signal_result, "symbol", "UNKNOWN"),
                "timeframe": timeframe or getattr(signal_result, "timeframe", "1h"),
                "direction": getattr(signal_result, "direction", "neutral"),
                "confidence": float(getattr(signal_result, "confidence", 0.5)),
                "edge_strength_score": int(getattr(signal_result, "edge_strength_score", 0)),
                "entry_price": float(getattr(signal_result, "entry_price", 0)),
                "stop_loss": _safe_float(getattr(signal_result, "stop_loss", None)),
                "take_profit": _safe_float(getattr(signal_result, "take_profit", None)),
                "reason": str(getattr(signal_result, "reason", "")),
                "decision_method": str(getattr(signal_result, "decision_method", "")) if hasattr(signal_result, "decision_method") else None,
                "model_agreement": _safe_float(getattr(signal_result, "model_agreement", None)),
                "explanation": str(getattr(signal_result, "explanation", "")),
                "strength": str(getattr(signal_result, "strength", "neutral")),
                "signal_type": "full",
                "generated_at": datetime.now(UTC),
            }

            signal_id = await self.repo.save_signal(signal_data)
            if signal_id is not None:
                self._captured_count += 1
                logger.debug(f"Captured signal {signal_id} [{symbol} {getattr(signal_result, 'direction', '?')}]")
            return signal_uuid

        except Exception as e:
            logger.error(f"Failed to capture signal: {e}")
            return None

    async def evaluate_pending_signals(self) -> int:
        evaluated = 0
        for interval_minutes in EVALUATION_INTERVALS_MINUTES:
            signals = await self.repo.get_signals_needing_evaluation(interval_minutes)
            for signal in signals:
                try:
                    await self._evaluate_signal_at_interval(signal, interval_minutes)
                    evaluated += 1
                except Exception as e:
                    logger.error(f"Evaluation failed for signal {signal.get('id')}: {e}")
        return evaluated

    async def _evaluate_signal_at_interval(self, signal: dict[str, Any], interval_minutes: int):
        symbol = signal["symbol"]
        entry_price = signal["entry_price"]
        direction = signal["direction"]
        generated_at = signal["generated_at"]

        bars_needed = max(100, interval_minutes * 2)
        df = await self.data_provider.get_rates(symbol, "1m", bars=bars_needed)
        if df is None or df.empty:
            logger.debug(f"No data for {symbol} at 1m, skipping interval {interval_minutes}m")
            return

        future_cutoff = generated_at + timedelta(minutes=interval_minutes)
        if not isinstance(df.index, pd.DatetimeIndex):
            df = df.copy()
            df.index = pd.to_datetime(df.index)
        if df.index.tz is None:
            gen_ts = pd.Timestamp(generated_at).tz_localize(None)
            cutoff_ts = pd.Timestamp(future_cutoff).tz_localize(None)
        else:
            gen_ts = pd.Timestamp(generated_at).tz_convert(df.index.tz)
            cutoff_ts = pd.Timestamp(future_cutoff).tz_convert(df.index.tz)
        future_prices = df[df.index >= gen_ts]
        future_prices = future_prices[future_prices.index <= cutoff_ts]

        if future_prices.empty:
            return

        price_at_eval = future_prices["close"].iloc[-1]
        price_change_pct = (price_at_eval - entry_price) / entry_price

        max_fav = _calc_excursion(future_prices, entry_price, direction, favorable=True)
        max_adv = _calc_excursion(future_prices, entry_price, direction, favorable=False)

        if direction == "buy":
            actual_dir = "up" if price_change_pct > 0 else "down"
            correct_move = price_change_pct > 0
        elif direction == "sell":
            actual_dir = "down" if price_change_pct < 0 else "up"
            correct_move = price_change_pct < 0
        else:
            actual_dir = "neutral"
            correct_move = abs(price_change_pct) < 0.001

        outcome = self._classify_outcome(direction, correct_move, max_fav, max_adv, price_change_pct)

        result_data = {
            "signal_id": signal["id"],
            "signal_uuid": signal["signal_uuid"],
            "interval": f"{interval_minutes}m",
            "price_at_signal": entry_price,
            "price_at_evaluation": float(price_at_eval),
            "price_change_pct": float(price_change_pct),
            "max_favorable_excursion": float(max_fav),
            "max_adverse_excursion": float(max_adv),
            "actual_direction": actual_dir,
            "outcome": outcome,
            "is_latest": True,
        }

        await self.repo.save_result(result_data)

    def _classify_outcome(
        self, direction: str, correct_move: bool, max_fav: float, max_adv: float, price_change: float
    ) -> str:
        from forex_ai_system.database.models.validation import SignalOutcome

        if direction == "neutral":
            if abs(price_change) < 0.001:
                return SignalOutcome.CORRECT.value
            return SignalOutcome.NEUTRAL.value

        if correct_move:
            if max_fav > abs(max_adv) * 1.5:
                return SignalOutcome.CORRECT.value
            if max_fav > 0:
                return SignalOutcome.PARTIAL_SUCCESS.value
            return SignalOutcome.NEUTRAL.value

        if max_fav > abs(max_adv):
            return SignalOutcome.PARTIAL_SUCCESS.value
        return SignalOutcome.INCORRECT.value

    async def get_status(self) -> dict[str, Any]:
        return {
            "captured_signals": self._captured_count,
            "engine_active": True,
            "evaluation_intervals_minutes": EVALUATION_INTERVALS_MINUTES,
        }

    async def get_performance(self, symbol: str | None = None) -> dict[str, Any]:
        return await self.metrics.compute_performance(self.repo, symbol)

    async def get_edge_score_analysis(self) -> dict[str, Any]:
        return await self.repo.get_edge_score_analysis()

    async def get_signals(
        self, symbol: str | None = None, direction: str | None = None,
        outcome: str | None = None, limit: int = 100, offset: int = 0
    ) -> dict[str, Any]:
        signals, total = await self.repo.get_signals(symbol, direction, outcome, limit, offset)
        return {"signals": signals, "total": total, "limit": limit, "offset": offset}

    async def get_dashboard_metrics(self) -> dict[str, Any]:
        return await self.metrics.compute_dashboard(self.repo)


def _calc_excursion(prices: pd.DataFrame, entry: float, direction: str, favorable: bool) -> float:
    if direction == "buy":
        extremes = prices["high"] if favorable else prices["low"]
    elif direction == "sell":
        extremes = prices["low"] if favorable else prices["high"]
    else:
        extremes = prices["close"]
    excursion = abs((extremes - entry) / entry)
    return float(excursion.max()) if not extremes.empty else 0.0


def _safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default
