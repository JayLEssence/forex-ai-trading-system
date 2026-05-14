from __future__ import annotations

from typing import Any

import numpy as np
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()


class PositionSizer:
    def __init__(self):
        self.methods: dict[str, Any] = {
            "fixed_percentage": self._fixed_percentage,
            "kelly_criterion": self._kelly_criterion,
            "fixed_risk": self._fixed_risk,
            "atr_based": self._atr_based,
        }

    def calculate(
        self,
        symbol: str,
        entry_price: float,
        stop_loss: float,
        account_balance: float,
        risk_percent: float = 1.0,
        method: str = "fixed_percentage",
        win_rate: float | None = None,
        avg_win: float | None = None,
        avg_loss: float | None = None,
        atr_value: float | None = None,
        confidence: float = 0.5,
        risk_multiplier: float = 1.0,
    ) -> float:
        method_func = self.methods.get(method, self._fixed_percentage)
        try:
            adjusted_risk = risk_percent * risk_multiplier
            adjusted_risk = max(0.1, min(adjusted_risk, settings.max_risk_per_trade))

            return method_func(
                symbol=symbol,
                entry_price=entry_price,
                stop_loss=stop_loss,
                account_balance=account_balance,
                risk_percent=adjusted_risk,
                win_rate=win_rate,
                avg_win=avg_win,
                avg_loss=avg_loss,
                atr_value=atr_value,
                confidence=confidence,
            )
        except Exception as e:
            logger.error(f"Position sizing error: {e}")
            return 0.01

    def _calculate_position_size(
        self,
        risk_amount: float,
        symbol: str,
        entry_price: float,
        stop_loss: float,
    ) -> float:
        pip_value = self._calculate_pip_value(symbol, entry_price)
        sl_distance_pips = abs(entry_price - stop_loss) / pip_value if pip_value > 0 else 0

        if sl_distance_pips <= 0:
            return 0.01

        position_size = risk_amount / (sl_distance_pips * 10)
        return self._round_lot_size(position_size)

    def _fixed_percentage(
        self,
        symbol: str,
        entry_price: float,
        stop_loss: float,
        account_balance: float,
        risk_percent: float = 1.0,
        **kwargs,
    ) -> float:
        risk_amount = account_balance * (risk_percent / 100)
        return self._calculate_position_size(risk_amount, symbol, entry_price, stop_loss)

    def _atr_based(
        self,
        symbol: str,
        entry_price: float,
        stop_loss: float,
        account_balance: float,
        risk_percent: float = 1.0,
        atr_value: float | None = None,
        confidence: float = 0.5,
        **kwargs,
    ) -> float:
        if atr_value and atr_value > 0:
            atr_stop = atr_value * 1.5
            dynamic_sl = atr_stop
            risk_amount = account_balance * (risk_percent / 100)
            position_size = risk_amount / (dynamic_sl * 100000) if dynamic_sl > 0 else 0.01
            position_size *= max(0.3, min(1.5, confidence * 2))
            return self._round_lot_size(abs(position_size))
        return self._fixed_percentage(
            symbol=symbol, entry_price=entry_price, stop_loss=stop_loss,
            account_balance=account_balance, risk_percent=risk_percent,
        )

    def _kelly_criterion(
        self,
        win_rate: float = 0.5,
        avg_win: float = 1.0,
        avg_loss: float = 1.0,
        account_balance: float = 10000,
        confidence: float = 0.5,
        **kwargs,
    ) -> float:
        if avg_loss == 0:
            return 0.01

        r = avg_win / avg_loss
        kelly_pct = win_rate - ((1 - win_rate) / r)
        kelly_pct = np.clip(kelly_pct, 0.01, 0.25)
        kelly_pct *= max(0.3, min(1.5, confidence * 2))

        return kelly_pct

    def _fixed_risk(
        self,
        account_balance: float,
        risk_percent: float = 1.0,
        **kwargs,
    ) -> float:
        risk_amount = account_balance * (risk_percent / 100)
        return risk_amount

    def _calculate_pip_value(self, symbol: str, price: float) -> float:
        if "JPY" in symbol:
            return 0.01
        elif "XAU" in symbol or "XAG" in symbol:
            return 0.10
        elif "BTC" in symbol or "ETH" in symbol:
            return 1.0
        else:
            return 0.0001

    def _round_lot_size(self, size: float) -> float:
        if size >= 1:
            return round(size, 2)
        elif size >= 0.1:
            return round(size, 2)
        else:
            return max(0.01, round(size, 2))

    def calculate_pip_value_usd(
        self, symbol: str, lot_size: float, price: float
    ) -> float:
        pip_size = self._calculate_pip_value(symbol, price)
        notional = lot_size * 100000

        if symbol.endswith("USD"):
            return notional * pip_size
        elif symbol.startswith("USD"):
            return notional * pip_size / price
        elif "JPY" in symbol:
            return notional * pip_size / price
        else:
            return notional * pip_size * price
