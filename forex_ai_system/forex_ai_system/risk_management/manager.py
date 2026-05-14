from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory
from forex_ai_system.risk_management.position_sizing import PositionSizer
from forex_ai_system.risk_management.rules import RiskRuleEngine

settings = get_settings()


class RiskManager:
    def __init__(self):
        self.position_sizer = PositionSizer()
        self.rule_engine = RiskRuleEngine()
        self.provider = DataProviderFactory.create_provider()

    async def validate_trade(
        self,
        symbol: str,
        direction: str,
        volume: float,
        price: float,
        user_id: int,
        account_id: int,
    ) -> dict[str, Any]:
        checks = []

        account_info = await self.provider.get_account_info()
        if not account_info:
            return {"allowed": False, "reason": "Cannot fetch account info"}

        positions = await self.provider.get_positions()
        open_trades = len(positions)

        checks.append(self._check_max_open_trades(open_trades))
        checks.append(self._check_daily_risk(account_info.get("daily_profit", 0)))
        checks.append(self._check_max_drawdown(account_info))
        checks.append(self._check_position_size(volume, price, account_info))
        checks.append(self._check_symbol_risk(symbol, direction))
        checks.append(self._check_trading_hours())
        checks.append(self._check_volume_limits(volume, account_info))

        rule_results = await self.rule_engine.evaluate_rules(
            user_id=user_id,
            symbol=symbol,
            direction=direction,
            volume=volume,
            price=price,
            account_info=account_info,
            open_positions=positions,
        )
        checks.extend(rule_results)

        failed_checks = [c for c in checks if not c["passed"]]
        if failed_checks:
            reasons = [c["reason"] for c in failed_checks]
            logger.warning(f"Risk check failed: {'; '.join(reasons)}")
            return {
                "allowed": False,
                "reason": "; ".join(reasons),
                "checks": failed_checks,
            }

        return {"allowed": True, "reason": "All risk checks passed", "checks": checks}

    def _check_max_open_trades(self, open_trades: int) -> dict[str, Any]:
        max_trades = settings.max_open_trades
        passed = open_trades < max_trades
        return {
            "passed": passed,
            "check": "max_open_trades",
            "current": open_trades,
            "limit": max_trades,
            "reason": f"Maximum {max_trades} open trades allowed ({open_trades} currently open)" if not passed else "",
        }

    def _check_daily_risk(self, daily_profit: float) -> dict[str, Any]:
        max_daily_risk = settings.max_daily_risk
        passed = abs(daily_profit) < max_daily_risk
        return {
            "passed": passed,
            "check": "daily_risk",
            "current": abs(daily_profit),
            "limit": max_daily_risk,
            "reason": f"Daily risk limit of {max_daily_risk}% exceeded" if not passed else "",
        }

    def _check_max_drawdown(self, account_info: dict[str, Any]) -> dict[str, Any]:
        max_dd = settings.max_drawdown_percent
        balance = account_info.get("balance", 10000)
        equity = account_info.get("equity", 10000)

        if balance <= 0:
            return {"passed": False, "check": "max_drawdown", "reason": "Account balance is zero or negative"}

        current_dd = (balance - equity) / balance * 100
        passed = current_dd < max_dd
        return {
            "passed": passed,
            "check": "max_drawdown",
            "current": current_dd,
            "limit": max_dd,
            "reason": f"Drawdown limit of {max_dd}% would be exceeded" if not passed else "",
        }

    def _check_position_size(
        self, volume: float, price: float, account_info: dict[str, Any]
    ) -> dict[str, Any]:
        balance = account_info.get("balance", 10000)
        max_risk_amount = balance * (settings.max_risk_per_trade / 100)

        if volume <= 0:
            return {"passed": False, "check": "position_size", "reason": "Invalid volume"}

        notional_value = volume * price * 100000
        position_risk_pct = notional_value / balance * 100

        passed = position_risk_pct <= settings.max_risk_per_trade
        return {
            "passed": passed,
            "check": "position_size",
            "current": position_risk_pct,
            "limit": settings.max_risk_per_trade,
            "notional": notional_value,
            "max_risk_amount": max_risk_amount,
            "reason": f"Position size would risk {position_risk_pct:.2f}% (max {settings.max_risk_per_trade}%)" if not passed else "",
        }

    def _check_symbol_risk(self, symbol: str, direction: str) -> dict[str, Any]:
        high_risk_pairs = ["XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD"]
        is_high_risk = symbol in high_risk_pairs

        return {
            "passed": not is_high_risk or settings.max_risk_per_trade > 1.0,
            "check": "symbol_risk",
            "symbol": symbol,
            "is_high_risk": is_high_risk,
            "reason": f"{symbol} is a high-risk instrument; consider reducing position size" if is_high_risk else "",
        }

    def _check_trading_hours(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        weekday = now.weekday()

        if weekday >= 5:
            return {
                "passed": True,
                "check": "trading_hours",
                "reason": "Weekend trading - reduced liquidity",
                "warning": True,
            }
        return {"passed": True, "check": "trading_hours"}

    def _check_volume_limits(self, volume: float, account_info: dict[str, Any]) -> dict[str, Any]:
        balance = account_info.get("balance", 10000)
        max_volume = balance / 1000

        passed = volume <= max_volume
        return {
            "passed": passed,
            "check": "volume_limits",
            "current": volume,
            "limit": max_volume,
            "reason": f"Volume {volume} exceeds maximum {max_volume:.2f} for account size" if not passed else "",
        }

    def calculate_position_size(
        self,
        symbol: str,
        entry_price: float,
        stop_loss: float,
        account_balance: float,
        risk_percent: float | None = None,
    ) -> float:
        return self.position_sizer.calculate(
            symbol=symbol,
            entry_price=entry_price,
            stop_loss=stop_loss,
            account_balance=account_balance,
            risk_percent=risk_percent or settings.default_risk_per_trade,
        )

    async def get_risk_summary(self, user_id: int, account_id: int) -> dict[str, Any]:
        account_info = await self.provider.get_account_info()
        positions = await self.provider.get_positions()

        balance = account_info.get("balance", 0)
        equity = account_info.get("equity", 0)

        return {
            "account_balance": balance,
            "account_equity": equity,
            "free_margin": account_info.get("free_margin", 0),
            "margin_level": account_info.get("margin_level", 0),
            "open_positions": len(positions),
            "max_positions": settings.max_open_trades,
            "daily_risk_used": abs(account_info.get("daily_profit", 0)),
            "daily_risk_limit": settings.max_daily_risk,
            "current_drawdown_pct": ((balance - equity) / balance * 100) if balance > 0 else 0,
            "max_drawdown_limit": settings.max_drawdown_percent,
            "risk_per_trade": settings.default_risk_per_trade,
            "demo_mode": settings.demo_mode,
        }
