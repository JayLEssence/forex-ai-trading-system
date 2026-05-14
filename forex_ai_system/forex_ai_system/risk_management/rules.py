from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()

MAX_SPREAD_PIPS = {
    "EURUSD": 15, "GBPUSD": 18, "USDJPY": 15, "USDCHF": 18,
    "USDCAD": 15, "AUDUSD": 15, "NZDUSD": 18, "XAUUSD": 50,
    "XAGUSD": 40, "BTCUSD": 100,
}

DEFAULT_MAX_SPREAD = 30

MIN_ADX_FOR_TREND = 20


class RiskRuleEngine:
    def __init__(self):
        self.rules = self._load_default_rules()

    def _load_default_rules(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "max_daily_loss",
                "enabled": True,
                "priority": 1,
                "check": self._check_max_daily_loss,
            },
            {
                "name": "max_consecutive_losses",
                "enabled": True,
                "priority": 2,
                "check": self._check_consecutive_losses,
            },
            {
                "name": "max_correlation",
                "enabled": True,
                "priority": 3,
                "check": self._check_correlation,
            },
            {
                "name": "news_filter",
                "enabled": True,
                "priority": 4,
                "check": self._check_news_filter,
            },
            {
                "name": "volatility_filter",
                "enabled": True,
                "priority": 5,
                "check": self._check_volatility,
            },
            {
                "name": "spread_filter",
                "enabled": True,
                "priority": 6,
                "check": self._check_spread,
            },
        ]

    async def evaluate_rules(
        self,
        user_id: int,
        symbol: str,
        direction: str,
        volume: float,
        price: float,
        account_info: dict[str, Any],
        open_positions: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        results = []

        for rule in self.rules:
            if not rule["enabled"]:
                continue

            try:
                result = await rule["check"](
                    user_id=user_id,
                    symbol=symbol,
                    direction=direction,
                    volume=volume,
                    price=price,
                    account_info=account_info,
                    open_positions=open_positions,
                )
                results.append(result)
            except Exception as e:
                logger.error(f"Rule {rule['name']} evaluation error: {e}")
                results.append({
                    "passed": True,
                    "check": rule["name"],
                    "warning": f"Rule evaluation error: {e}",
                })

        return results

    async def _check_max_daily_loss(
        self, account_info: dict[str, Any], **kwargs
    ) -> dict[str, Any]:
        daily_profit = account_info.get("daily_profit", 0)
        max_loss = abs(account_info.get("balance", 10000)) * (settings.max_daily_risk / 100)

        if daily_profit < -max_loss:
            return {
                "passed": False,
                "check": "max_daily_loss",
                "current": daily_profit,
                "limit": -max_loss,
                "reason": f"Daily loss limit reached: {daily_profit:.2f} (limit: {-max_loss:.2f})",
            }

        return {"passed": True, "check": "max_daily_loss"}

    async def _check_consecutive_losses(
        self, open_positions: list[dict[str, Any]], **kwargs
    ) -> dict[str, Any]:
        losing_positions = [p for p in open_positions if p.get("profit", 0) < 0]

        if len(losing_positions) >= 5:
            return {
                "passed": False,
                "check": "consecutive_losses",
                "current": len(losing_positions),
                "limit": 5,
                "reason": f"Too many losing positions ({len(losing_positions)})",
            }

        return {"passed": True, "check": "consecutive_losses"}

    async def _check_correlation(
        self, symbol: str, open_positions: list[dict[str, Any]], **kwargs
    ) -> dict[str, Any]:
        from forex_ai_system.risk_management.correlation_manager import CorrelationManager
        cm = CorrelationManager()
        risk = cm.get_correlation_risk(symbol, open_positions)

        if risk["is_overexposed"]:
            pairs = ", ".join(p["symbol"] for p in risk["high_correlation_pairs"])
            return {
                "passed": False,
                "check": "correlation",
                "current": risk["total_correlation_risk"],
                "limit": 0.15,
                "reason": f"Correlation risk too high with: {pairs}",
            }

        return {
            "passed": True,
            "check": "correlation",
            "correlation_risk": risk,
        }

    async def _check_news_filter(self, symbol: str, **kwargs) -> dict[str, Any]:
        from forex_ai_system.risk_management.circuit_breaker import CircuitBreaker
        cb = CircuitBreaker()
        if cb.is_near_high_impact_news():
            return {
                "passed": True,
                "check": "news_filter",
                "warning": "Near high-impact news event - reducing position size recommended",
                "reduce_size": 0.5,
            }

        now = datetime.now(UTC)
        if now.weekday() == 4 and 12 <= now.hour <= 14:
            return {
                "passed": True,
                "check": "news_filter",
                "warning": "NFP Friday - reduce position sizes",
                "reduce_size": 0.5,
            }

        return {"passed": True, "check": "news_filter"}

    async def _check_volatility(self, symbol: str, price: float,
                                 account_info: dict[str, Any], **kwargs) -> dict[str, Any]:
        atr_pct = kwargs.get("atr_pct", kwargs.get("atr", 0)) / price if price > 0 else 0

        if atr_pct > 0.02:
            return {
                "passed": True,
                "check": "volatility_filter",
                "warning": f"High volatility ({atr_pct:.2%})",
                "reduce_size": 0.5,
            }

        return {"passed": True, "check": "volatility_filter"}

    async def _check_spread(self, symbol: str, price: float,
                             account_info: dict[str, Any], **kwargs) -> dict[str, Any]:
        spread = kwargs.get("spread", kwargs.get("spread_value", 10))
        max_spread = MAX_SPREAD_PIPS.get(symbol, DEFAULT_MAX_SPREAD)

        if spread > max_spread * 1.5:
            return {
                "passed": False,
                "check": "spread_filter",
                "current": spread,
                "limit": max_spread,
                "reason": f"Spread {spread} too high for {symbol} (max: {max_spread})",
            }

        if spread > max_spread:
            return {
                "passed": True,
                "check": "spread_filter",
                "warning": f"Spread {spread} elevated (normal: {max_spread})",
                "reduce_size": 0.7,
            }

        return {"passed": True, "check": "spread_filter"}
