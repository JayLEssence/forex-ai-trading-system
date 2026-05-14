from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

FOREX_MARKET_HOURS = {
    "asian": {"open": 0, "close": 9, "tz_offset": 0},
    "london": {"open": 7, "close": 16, "tz_offset": 0},
    "ny": {"open": 13, "close": 22, "tz_offset": 0},
    "london_ny_overlap": {"open": 13, "close": 16, "tz_offset": 0},
}

KNOWN_HOLIDAYS_2026: set[tuple[int, int, int]] = {
    (2026, 1, 1), (2026, 1, 19), (2026, 2, 16), (2026, 4, 3),
    (2026, 5, 25), (2026, 6, 19), (2026, 7, 3), (2026, 9, 7),
    (2026, 11, 26), (2026, 12, 24), (2026, 12, 25), (2026, 12, 31),
}

SPARSELY_TRADED = {
    "asian": {"symbols": {"NZDUSD", "AUDUSD"}},
}

ECONOMIC_EVENTS_WEEKLY = {
    0: [],  # Monday
    1: [{"hour": 14, "name": "US JOLTS"}],
    2: [{"hour": 13, "name": "US ADP Employment"}],
    3: [{"hour": 13, "name": "US GDP"}, {"hour": 14, "name": "US ISM Manufacturing"}],
    4: [{"hour": 12, "name": "US Non-Farm Payrolls"}, {"hour": 14, "name": "US ISM Services"}],
    5: [],  # Saturday
    6: [],  # Sunday
}


class MarketCalendar:
    @staticmethod
    def is_weekend(dt: datetime | None = None) -> bool:
        dt = dt or datetime.now(UTC)
        return dt.weekday() >= 5

    @staticmethod
    def is_known_holiday(dt: datetime | None = None) -> bool:
        dt = dt or datetime.now(UTC)
        return (dt.year, dt.month, dt.day) in KNOWN_HOLIDAYS_2026

    @staticmethod
    def is_market_open(symbol: str = "EURUSD", dt: datetime | None = None) -> bool:
        dt = dt or datetime.now(UTC)
        if MarketCalendar.is_weekend(dt):
            return False
        if MarketCalendar.is_known_holiday(dt):
            return False
        return True

    @staticmethod
    def is_friday_ny_close(dt: datetime | None = None) -> bool:
        dt = dt or datetime.now(UTC)
        return dt.weekday() == 4 and dt.hour >= 21

    @staticmethod
    def is_sunday_open(dt: datetime | None = None) -> bool:
        dt = dt or datetime.now(UTC)
        return dt.weekday() == 6 and dt.hour >= 22

    @staticmethod
    def get_current_session(dt: datetime | None = None) -> str:
        dt = dt or datetime.now(UTC)
        hour = dt.hour
        if hour >= FOREX_MARKET_HOURS["london_ny_overlap"]["open"] and \
           hour < FOREX_MARKET_HOURS["london_ny_overlap"]["close"]:
            return "london_ny_overlap"
        if hour >= FOREX_MARKET_HOURS["ny"]["open"] and \
           hour < FOREX_MARKET_HOURS["ny"]["close"]:
            return "ny"
        if hour >= FOREX_MARKET_HOURS["london"]["open"] and \
           hour < FOREX_MARKET_HOURS["london"]["close"]:
            return "london"
        if hour >= FOREX_MARKET_HOURS["asian"]["open"] and \
           hour < FOREX_MARKET_HOURS["asian"]["close"]:
            return "asian"
        return "off_hours"

    @staticmethod
    def get_session_liquidity(session: str) -> str:
        liquidity = {
            "london_ny_overlap": "very_high",
            "london": "high",
            "ny": "high",
            "asian": "low",
            "off_hours": "very_low",
        }
        return liquidity.get(session, "medium")

    @staticmethod
    def next_market_open(dt: datetime | None = None) -> datetime:
        dt = dt or datetime.now(UTC)
        current = dt
        for _ in range(14):
            current += timedelta(hours=1)
            if MarketCalendar.is_market_open("EURUSD", current):
                return current
        return dt + timedelta(days=1)

    @staticmethod
    def minutes_until_close(dt: datetime | None = None) -> int:
        dt = dt or datetime.now(UTC)
        if MarketCalendar.is_weekend(dt):
            return 0
        if MarketCalendar.is_friday_ny_close(dt):
            return (22 - dt.hour) * 60 - dt.minute
        return 24 * 60

    @staticmethod
    def get_nearby_events(hours_ahead: int = 4) -> list[dict[str, Any]]:
        now = datetime.now(UTC)
        events = []
        today_events = ECONOMIC_EVENTS_WEEKLY.get(now.weekday(), [])
        for event in today_events:
            event_time = now.replace(hour=event["hour"], minute=30, second=0, microsecond=0)
            if 0 <= (event_time - now).total_seconds() / 3600 <= hours_ahead:
                events.append({
                    "name": event["name"],
                    "time": event_time.isoformat(),
                    "hours_away": round((event_time - now).total_seconds() / 3600, 1),
                })
        return events

    @staticmethod
    def summary() -> dict[str, Any]:
        now = datetime.now(UTC)
        session = MarketCalendar.get_current_session(now)
        return {
            "timestamp": now.isoformat(),
            "utc_time": now.strftime("%H:%M UTC"),
            "weekday": now.strftime("%A"),
            "is_weekend": MarketCalendar.is_weekend(now),
            "is_holiday": MarketCalendar.is_known_holiday(now),
            "is_market_open": MarketCalendar.is_market_open(dt=now),
            "current_session": session,
            "session_liquidity": MarketCalendar.get_session_liquidity(session),
            "nearby_events": MarketCalendar.get_nearby_events(),
            "next_market_open": MarketCalendar.next_market_open(now).isoformat(),
        }
