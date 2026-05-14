from __future__ import annotations

from collections import deque
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import joblib
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()

TRADING_SESSIONS = {
    "asian": {"open": 0, "close": 9},
    "london": {"open": 7, "close": 16},
    "ny": {"open": 13, "close": 22},
    "london_ny_overlap": {"open": 13, "close": 16},
}

HIGH_IMPACT_NEWS_TIMES = {
    0: [],  # Monday
    1: [],  # Tuesday
    2: [],  # Wednesday
    3: [],  # Thursday
    4: [(12, 30), (13, 30)],  # Friday - NFP, etc
    5: [],  # Saturday
    6: [],  # Sunday
}


class CircuitBreakerState:
    def __init__(self):
        self.daily_pnl: float = 0.0
        self.daily_trades: int = 0
        self.consecutive_losses: int = 0
        self.consecutive_wins: int = 0
        self.last_trade_time: datetime | None = None
        self.current_date: date = date.today()
        self.trade_history: deque[dict[str, Any]] = deque(maxlen=100)
        self.circuit_triggered: bool = False
        self.trigger_reason: str = ""
        self.triggered_at: datetime | None = None

    def reset_daily(self):
        self.daily_pnl = 0.0
        self.daily_trades = 0
        self.current_date = date.today()

    def to_dict(self) -> dict[str, Any]:
        return {
            "daily_pnl": self.daily_pnl,
            "daily_trades": self.daily_trades,
            "consecutive_losses": self.consecutive_losses,
            "consecutive_wins": self.consecutive_wins,
            "circuit_triggered": self.circuit_triggered,
            "trigger_reason": self.trigger_reason,
        }


class CircuitBreaker:
    def __init__(self):
        self.state = CircuitBreakerState()
        self.state_path = settings.data_dir / "circuit_breaker_state.pkl"
        self._load_state()

    def _load_state(self):
        path: Path = self.state_path
        if path.exists():
            try:
                loaded = joblib.load(str(path))
                if isinstance(loaded, CircuitBreakerState):
                    self.state = loaded
                    if self.state.current_date != date.today():
                        self.state.reset_daily()
                    logger.info("Circuit breaker state loaded")
            except Exception as e:
                logger.warning(f"Failed to load circuit breaker state: {e}")

    def _save_state(self):
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(self.state, str(self.state_path))
        except Exception as e:
            logger.warning(f"Failed to save circuit breaker state: {e}")

    def record_trade(self, pnl: float, symbol: str, direction: str, volume: float):
        if date.today() != self.state.current_date:
            self.state.reset_daily()

        self.state.daily_pnl += pnl
        self.state.daily_trades += 1
        self.state.last_trade_time = datetime.now(UTC)

        if pnl < 0:
            self.state.consecutive_losses += 1
            self.state.consecutive_wins = 0
        else:
            self.state.consecutive_wins += 1
            self.state.consecutive_losses = 0

        self.state.trade_history.append({
            "timestamp": datetime.now(UTC),
            "symbol": symbol,
            "direction": direction,
            "volume": volume,
            "pnl": pnl,
        })

        self._check_triggers()
        self._save_state()

    def _check_triggers(self):
        if self.state.circuit_triggered:
            return

        balance = 10000.0
        max_daily_loss = balance * (settings.max_daily_risk / 100)
        if self.state.daily_pnl < -max_daily_loss:
            self._trigger(f"Daily loss limit: {self.state.daily_pnl:.2f} (max: {-max_daily_loss:.2f})")
            return

        if self.state.consecutive_losses >= 5:
            self._trigger(f"Consecutive losses: {self.state.consecutive_losses}")
            return

    def _trigger(self, reason: str):
        self.state.circuit_triggered = True
        self.state.trigger_reason = reason
        self.state.triggered_at = datetime.now(UTC)
        logger.warning(f"CIRCUIT BREAKER TRIGGERED: {reason}")

    def reset_circuit(self):
        self.state.circuit_triggered = False
        self.state.trigger_reason = ""
        self.state.triggered_at = None
        logger.info("Circuit breaker reset")

    def can_trade(self, symbol: str = "") -> tuple[bool, str]:
        if self.state.circuit_triggered:
            remaining = datetime.now(UTC) - (self.state.triggered_at or datetime.now(UTC))
            if remaining < timedelta(hours=4):
                return False, self.state.trigger_reason
            self.reset_circuit()

        if date.today() != self.state.current_date:
            self.state.reset_daily()

        if self.state.daily_trades >= 20:
            return False, "Daily trade limit reached (20 max)"

        return True, ""

    def get_session(self) -> str:
        hour = datetime.now(UTC).hour
        if hour >= TRADING_SESSIONS["london_ny_overlap"]["open"] and \
           hour < TRADING_SESSIONS["london_ny_overlap"]["close"]:
            return "london_ny_overlap"
        if hour >= TRADING_SESSIONS["ny"]["open"] and \
           hour < TRADING_SESSIONS["ny"]["close"]:
            return "ny"
        if hour >= TRADING_SESSIONS["london"]["open"] and \
           hour < TRADING_SESSIONS["london"]["close"]:
            return "london"
        if hour >= TRADING_SESSIONS["asian"]["open"] and \
           hour < TRADING_SESSIONS["asian"]["close"]:
            return "asian"
        return "off_hours"

    def get_session_volatility_multiplier(self) -> float:
        session = self.get_session()
        multipliers = {
            "london_ny_overlap": 1.3,
            "london": 1.1,
            "ny": 1.15,
            "asian": 0.7,
            "off_hours": 0.5,
        }
        return multipliers.get(session, 1.0)

    def is_near_high_impact_news(self) -> bool:
        now = datetime.now(UTC)
        weekday = now.weekday()
        if weekday not in HIGH_IMPACT_NEWS_TIMES:
            return False
        for hour, minute in HIGH_IMPACT_NEWS_TIMES[weekday]:
            news_time = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if abs((now - news_time).total_seconds()) < 3600:
                return True
        return False

    def get_risk_multiplier(self, confidence: float) -> float:
        base = 1.0
        session_mult = self.get_session_volatility_multiplier()

        if confidence < 0.5:
            base *= 0.3
        elif confidence < 0.6:
            base *= 0.5
        elif confidence < 0.7:
            base *= 0.75
        elif confidence < 0.8:
            base *= 1.0
        else:
            base *= 1.2

        if self.state.consecutive_losses >= 3:
            base *= 0.5

        if self.is_near_high_impact_news():
            base *= 0.5

        if self.state.daily_pnl < 0:
            drawdown_ratio = abs(self.state.daily_pnl) / (
                10000 * settings.max_daily_risk / 100
            )
            base *= max(0.3, 1.0 - drawdown_ratio)

        base *= session_mult
        return max(0.1, min(base, 2.0))

    def summary(self) -> dict[str, Any]:
        return {
            **self.state.to_dict(),
            "session": self.get_session(),
            "session_volatility": self.get_session_volatility_multiplier(),
            "near_news": self.is_near_high_impact_news(),
            "can_trade": self.can_trade()[0],
        }
