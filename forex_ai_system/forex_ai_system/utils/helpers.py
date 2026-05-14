from __future__ import annotations

import re
from datetime import timedelta

from forex_ai_system.config import get_settings

settings = get_settings()

SUPPORTED_SYMBOLS = {
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD",
    "AUDUSD", "NZDUSD", "EURGBP", "EURJPY", "GBPJPY",
    "EURCHF", "GBPCHF", "AUDJPY", "CADJPY", "CHFJPY",
    "EURAUD", "GBPAUD", "EURCAD", "GBPCAD", "AUDCAD",
    "NZDCAD", "AUDNZD", "XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD",
}

SUPPORTED_TIMEFRAMES = {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1mo"}

TIMEFRAME_MINUTES = {
    "1m": 1, "5m": 5, "15m": 15, "30m": 30,
    "1h": 60, "4h": 240, "1d": 1440, "1w": 10080, "1mo": 43200,
}


def calculate_pips(symbol: str, price1: float, price2: float) -> float:
    pip_value = get_pip_size(symbol)
    if pip_value == 0:
        return 0.0
    return (price1 - price2) / pip_value


def pips_to_price(symbol: str, pips: float) -> float:
    return pips * get_pip_size(symbol)


def price_to_pips(symbol: str, price: float) -> float:
    pip_value = get_pip_size(symbol)
    if pip_value == 0:
        return 0.0
    return price / pip_value


def get_pip_size(symbol: str) -> float:
    if "JPY" in symbol:
        return 0.01
    elif "XAU" in symbol or "XAG" in symbol:
        return 0.10
    elif "BTC" in symbol or "ETH" in symbol:
        return 1.0
    else:
        return 0.0001


def format_currency(value: float, currency: str = "USD") -> str:
    return f"{currency} {value:,.2f}"


def format_percent(value: float, decimals: int = 2) -> str:
    return f"{value:+.{decimals}f}%"


def calculate_pip_value(symbol: str, lot_size: float = 1.0) -> float:
    pip_size = get_pip_size(symbol)
    return lot_size * 100000 * pip_size


def validate_symbol(symbol: str) -> bool:
    return symbol.upper() in SUPPORTED_SYMBOLS


def validate_timeframe(timeframe: str) -> bool:
    return timeframe in SUPPORTED_TIMEFRAMES


def parse_timeframe_minutes(timeframe: str) -> int:
    return TIMEFRAME_MINUTES.get(timeframe, 60)


def calculate_sl_tp_from_pips(
    entry_price: float,
    direction: str,
    stop_loss_pips: int,
    take_profit_pips: int,
    symbol: str,
) -> tuple[float, float]:
    pip_size = get_pip_size(symbol)

    if direction == "buy":
        sl = entry_price - (stop_loss_pips * pip_size)
        tp = entry_price + (take_profit_pips * pip_size)
    else:
        sl = entry_price + (stop_loss_pips * pip_size)
        tp = entry_price - (take_profit_pips * pip_size)

    return round(sl, 5), round(tp, 5)


def calculate_pnl(
    entry_price: float,
    exit_price: float,
    volume: float,
    direction: str,
    symbol: str,
) -> float:
    pip_size = get_pip_size(symbol)
    pips = (exit_price - entry_price) / pip_size if pip_size > 0 else 0

    if direction == "sell":
        pips = -pips

    return pips * volume * 10


def calculate_risk_amount(
    balance: float, risk_percent: float, entry_price: float,
    stop_loss: float, volume: float, symbol: str,
) -> float:
    risk_amount = balance * (risk_percent / 100)
    return risk_amount


def format_duration(seconds: int) -> str:
    return str(timedelta(seconds=seconds))


def sanitize_input(text: str) -> str:
    return re.sub(r"[<>&'\"]", "", text)
