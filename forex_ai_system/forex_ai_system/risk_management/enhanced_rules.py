from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()

WEEKEND_CLOSE_HOUR = 21
WEEKEND_CLOSE_MINUTE = 55
WEEKEND_REOPEN_HOUR = 22
WEEKEND_REOPEN_MINUTE = 5
SUNDAY_OPEN_HOUR = 22
SUNDAY_OPEN_MINUTE = 0
MAX_POSITION_AGE_HOURS = 168
SLIPPAGE_BASIS_POINTS_BASE = 0.5
HOLIDAY_CALENDAR_OVERRIDE: set[str] = set()


class WeekendPreCloseLiquidation:
    def __init__(self):
        self.liquidation_window_minutes = 10
        self.liquidation_threshold_pips = 5

    def is_weekend_close_window(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(UTC)
        if now.weekday() == 4:
            if now.hour == WEEKEND_CLOSE_HOUR and now.minute >= WEEKEND_CLOSE_MINUTE:
                return True
            if now.hour > WEEKEND_CLOSE_HOUR:
                return True
        if now.weekday() == 5:
            return True
        if now.weekday() == 6 and (now.hour < SUNDAY_OPEN_HOUR or (now.hour == SUNDAY_OPEN_HOUR and now.minute < SUNDAY_OPEN_MINUTE)):
            return True
        return False

    def should_liquidate(self, position: dict[str, Any], now: datetime | None = None) -> tuple[bool, str]:
        if not self.is_weekend_close_window(now):
            return False, ""
        profit = position.get("profit", 0)
        if profit < self.liquidation_threshold_pips:
            return True, f"Weekend close window: liquidating position with profit {profit}"
        return False, ""

    def get_weekend_risk_assessment(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        in_window = self.is_weekend_close_window(now)
        hours_to_reopen = 0
        if in_window and now.weekday() == 6:
            hours_to_reopen = (SUNDAY_OPEN_HOUR - now.hour) % 24
        return {
            "in_weekend_close_window": in_window,
            "hours_to_market_reopen": hours_to_reopen,
            "liquidation_window_minutes": self.liquidation_window_minutes,
        }


class HolidayLiquidityFilter:
    def __init__(self):
        self.major_holidays_2026: dict[str, list[str]] = {
            "new_years": ["2026-01-01"],
            "mlk_day": ["2026-01-19"],
            "presidents_day": ["2026-02-16"],
            "good_friday": ["2026-04-03"],
            "memorial_day": ["2026-05-25"],
            "juneteenth": ["2026-06-19"],
            "independence_day": ["2026-07-03"],
            "labor_day": ["2026-09-07"],
            "thanksgiving": ["2026-11-26"],
            "christmas": ["2026-12-25"],
        }
        self.low_liquidity_spread_multiplier = 3.0
        self.holiday_volume_threshold = 0.3

    def is_holiday(self, date: datetime | None = None) -> bool:
        date = date or datetime.now(UTC)
        date_str = date.strftime("%Y-%m-%d")
        holidays_pool = set()
        for dates in self.major_holidays_2026.values():
            holidays_pool.update(dates)
        holidays_pool.update(HOLIDAY_CALENDAR_OVERRIDE)
        return date_str in holidays_pool

    def assess_liquidity_risk(self, spread: float, normal_spread: float, volume_ratio: float) -> dict[str, Any]:
        holiday = self.is_holiday()
        spread_ratio = spread / normal_spread if normal_spread > 0 else 1.0
        low_volume = volume_ratio < self.holiday_volume_threshold
        high_spread = spread_ratio > self.low_liquidity_spread_multiplier
        high_risk = holiday and (low_volume or high_spread)

        return {
            "is_holiday": holiday,
            "spread_ratio": round(spread_ratio, 2),
            "volume_ratio": round(volume_ratio, 2),
            "high_risk": high_risk,
            "message": "Holiday low liquidity: adjusting execution" if high_risk else "",
        }


class BrokerLatencyWatchdog:
    def __init__(self):
        self.latency_samples: list[float] = []
        self.max_samples = 100
        self.warning_threshold_ms = 500
        self.critical_threshold_ms = 2000
        self.last_latency_ms: float = 0.0
        self.consecutive_slow_responses = 0

    def record_latency(self, latency_ms: float):
        self.last_latency_ms = latency_ms
        self.latency_samples.append(latency_ms)
        if len(self.latency_samples) > self.max_samples:
            self.latency_samples.pop(0)
        if latency_ms > self.critical_threshold_ms:
            self.consecutive_slow_responses += 1
        else:
            self.consecutive_slow_responses = 0

    def get_average_latency(self) -> float:
        if not self.latency_samples:
            return 0.0
        return sum(self.latency_samples) / len(self.latency_samples)

    def assess_broker_health(self) -> dict[str, Any]:
        avg_latency = self.get_average_latency()
        if avg_latency > self.critical_threshold_ms or self.consecutive_slow_responses > 5:
            status = "critical"
        elif avg_latency > self.warning_threshold_ms:
            status = "degraded"
        else:
            status = "healthy"
        return {
            "status": status,
            "average_latency_ms": round(avg_latency, 1),
            "last_latency_ms": round(self.last_latency_ms, 1),
            "consecutive_slow_responses": self.consecutive_slow_responses,
            "samples": len(self.latency_samples),
        }


class SlippageEstimator:
    def __init__(self):
        self.historical_slippage: dict[str, list[float]] = {}

    def estimate_slippage(self, symbol: str, volume: float, spread: float, volatility: float) -> float:
        base_bps = SLIPPAGE_BASIS_POINTS_BASE
        volume_factor = min(volume / 1.0, 3.0)
        volatility_factor = min(volatility * 100, 2.0)
        spread_factor = max(spread / 2.0, 0.5)

        estimated = base_bps * volume_factor * volatility_factor * spread_factor
        historical = self.historical_slippage.get(symbol, [])
        if historical:
            historical_avg = sum(historical) / len(historical)
            estimated = (estimated + historical_avg) / 2

        logger.debug(f"Slippage estimate for {symbol}: {estimated:.2f} bps")
        return round(estimated, 2)

    def record_actual_slippage(self, symbol: str, expected_price: float, executed_price: float):
        if expected_price <= 0:
            return
        slippage_bps = abs((executed_price - expected_price) / expected_price) * 10000
        if symbol not in self.historical_slippage:
            self.historical_slippage[symbol] = []
        self.historical_slippage[symbol].append(slippage_bps)
        if len(self.historical_slippage[symbol]) > 100:
            self.historical_slippage[symbol].pop(0)


class DynamicExecutionConfidence:
    def __init__(self):
        self.base_confidence_threshold = 0.6
        self.latency_penalty = 0.05
        self.slippage_penalty = 0.03
        self.spread_penalty_factor = 0.02

    def adjust_confidence(
        self,
        base_confidence: float,
        broker_latency_ms: float = 0,
        estimated_slippage_bps: float = 0,
        spread: float = 0,
        in_weekend_window: bool = False,
        is_holiday: bool = False,
    ) -> tuple[float, str]:
        adjusted = base_confidence
        reasons: list[str] = []

        if broker_latency_ms > 500:
            penalty = min((broker_latency_ms / 1000) * self.latency_penalty, 0.2)
            adjusted -= penalty
            reasons.append(f"latency penalty -{penalty:.2f}")

        if estimated_slippage_bps > 2.0:
            penalty = min(estimated_slippage_bps * self.slippage_penalty * 0.1, 0.15)
            adjusted -= penalty
            reasons.append(f"slippage penalty -{penalty:.2f}")

        if spread > 5:
            penalty = min(spread * self.spread_penalty_factor * 0.1, 0.1)
            adjusted -= penalty
            reasons.append(f"spread penalty -{penalty:.2f}")

        if in_weekend_window:
            adjusted -= 0.1
            reasons.append("weekend window -0.10")

        if is_holiday:
            adjusted -= 0.15
            reasons.append("holiday -0.15")

        adjusted = max(0.0, min(1.0, adjusted))
        return adjusted, "; ".join(reasons) if reasons else "no adjustment"


class PositionAgingRisk:
    def __init__(self):
        self.max_age_hours = MAX_POSITION_AGE_HOURS
        self.aging_penalty_per_day = 0.05
        self.aging_alert_days = [1, 3, 5, 7]

    def assess_position_age(self, open_time: datetime | None, current_time: datetime | None = None) -> dict[str, Any]:
        if open_time is None:
            return {"age_hours": 0, "risk_level": "unknown", "should_close": False, "reason": ""}

        current_time = current_time or datetime.now(UTC)
        age_hours = (current_time - open_time).total_seconds() / 3600
        age_days = age_hours / 24

        if age_hours > self.max_age_hours:
            risk_level = "critical"
            should_close = True
            reason = f"Position age {age_days:.1f}d exceeds max {self.max_age_hours/24:.0f}d"
        elif age_hours > self.max_age_hours * 0.75:
            risk_level = "high"
            should_close = False
            reason = f"Position aged {age_days:.1f}d, approaching max"
        elif age_hours > self.max_age_hours * 0.5:
            risk_level = "medium"
            should_close = False
            reason = f"Position aged {age_days:.1f}d, consider reviewing"
        else:
            risk_level = "low"
            should_close = False
            reason = ""

        days_rounded = int(age_days)
        alert = days_rounded in self.aging_alert_days

        return {
            "age_hours": round(age_hours, 1),
            "age_days": round(age_days, 1),
            "risk_level": risk_level,
            "should_close": should_close,
            "reason": reason,
            "alert": alert,
            "confidence_penalty": min(age_days * self.aging_penalty_per_day, 0.3),
        }
