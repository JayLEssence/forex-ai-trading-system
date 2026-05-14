from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger

from forex_ai_system.market_data import DataProviderFactory

TRADING_SESSION_ASIAN = "asian"
TRADING_SESSION_LONDON = "london"
TRADING_SESSION_NEWYORK = "new_york"

MARKET_REGIME_TRENDING = "trending"
MARKET_REGIME_RANGING = "ranging"
MARKET_REGIME_HIGH_VOL = "high_volatility"
MARKET_REGIME_LOW_VOL = "low_volatility"


def classify_trading_session(dt: datetime) -> str:
    h = dt.hour
    if 0 <= h < 8:
        return TRADING_SESSION_ASIAN
    if 8 <= h < 16:
        return TRADING_SESSION_LONDON
    return TRADING_SESSION_NEWYORK


def classify_market_regime(df: pd.DataFrame, atr_percentile: float = 0.5) -> str:
    if len(df) < 30:
        return MARKET_REGIME_RANGING
    close = df["close"]
    high = df["high"]
    low = df["low"]
    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low - close.shift()).abs(),
    ], axis=1).max(axis=1)
    atr = tr.rolling(14).mean().iloc[-1] if len(tr) >= 14 else tr.mean()
    atr_pct = atr / close.iloc[-1] * 100 if close.iloc[-1] != 0 else 0
    hist_atr = tr.rolling(14).mean().dropna()
    if len(hist_atr) > 1:
        vol_percentile = (atr > hist_atr).mean()
    else:
        vol_percentile = 0.5
    high_vol = vol_percentile > 0.7 or atr_pct > 0.5
    low_vol = vol_percentile < 0.3 and atr_pct < 0.1
    sma_20 = close.rolling(20).mean()
    sma_50 = close.rolling(50).mean()
    slope_20 = sma_20.diff(5).mean() if len(sma_20) > 5 else 0
    slope_50 = sma_50.diff(10).mean() if len(sma_50) > 10 else 0
    adx_val = df["close"].rolling(14).std() / close.iloc[-1] * 100 if close.iloc[-1] != 0 else 0
    trending = abs(slope_20) > 0.0001 or abs(slope_50) > 0.0001 or adx_val > 0.3
    if high_vol:
        return MARKET_REGIME_HIGH_VOL
    if low_vol:
        return MARKET_REGIME_LOW_VOL
    if trending:
        return MARKET_REGIME_TRENDING
    return MARKET_REGIME_RANGING


@dataclass
class BacktestTrade:
    entry_time: datetime
    exit_time: datetime
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    volume: float
    stop_loss: float | None = None
    take_profit: float | None = None
    profit_loss: float = 0.0
    profit_loss_pips: float = 0.0
    profit_loss_percent: float = 0.0
    risk_reward_ratio: float = 0.0
    exit_reason: str = ""
    bars_held: int = 0
    entry_time_index: int = 0
    signal_confidence: float | None = None
    trading_session: str = ""
    market_regime: str = ""


@dataclass
class BacktestResult:
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    total_profit: float = 0.0
    total_loss: float = 0.0
    net_profit: float = 0.0
    profit_factor: float = 0.0
    expected_payoff: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    max_drawdown: float = 0.0
    max_drawdown_percent: float = 0.0
    final_balance: float = 0.0
    total_return: float = 0.0
    total_return_percent: float = 0.0
    average_win: float = 0.0
    average_loss: float = 0.0
    largest_win: float = 0.0
    largest_loss: float = 0.0
    average_bars_held: float = 0.0
    kelly_criterion: float = 0.0
    recovery_factor: float = 0.0
    risk_of_ruin: float = 0.0
    equity_curve: list[float] = field(default_factory=list)
    drawdown_curve: list[float] = field(default_factory=list)
    trades: list[BacktestTrade] = field(default_factory=list)
    error_message: str = ""


class BacktestEngine:
    def __init__(self):
        self.data_provider = DataProviderFactory.create_provider()
        self.results: dict[str, BacktestResult] = {}

    async def run(
        self,
        strategy_func: Callable,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
        initial_balance: float = 10000.0,
        risk_per_trade: float = 1.0,
        commission: float = 0.00007,
        slippage: float = 0.0001,
        parameters: dict[str, Any] | None = None,
    ) -> BacktestResult:
        result = BacktestResult()
        result.final_balance = initial_balance

        try:
            df = await self._load_historical_data(symbol, timeframe, start_date, end_date)
            if df is None or df.empty:
                raise ValueError(f"No historical data for {symbol} {timeframe}")

            balance = initial_balance
            equity_curve = [balance]
            trades: list[BacktestTrade] = []
            open_trade: BacktestTrade | None = None
            peak_balance = balance

            for i in range(50, len(df)):
                current_data = df.iloc[:i + 1]
                current_price = current_data["close"].iloc[-1]

                if open_trade:
                    closed = self._check_exit(
                        open_trade, current_data, current_price
                    )
                    if closed:
                        pnl = self._calculate_pnl(open_trade, current_price)
                        open_trade.exit_price = current_price
                        open_trade.profit_loss = pnl
                        open_trade.profit_loss_percent = (pnl / balance) * 100
                        open_trade.exit_time = df.index[i]
                        open_trade.bars_held = i - open_trade.entry_time_index
                        open_trade.exit_reason = "exit_signal"

                        balance += pnl
                        trades.append(open_trade)
                        open_trade = None
                else:
                    signal = strategy_func(current_data, parameters)
                    if signal and signal.get("action") in ("buy", "sell"):
                        volume = self._calculate_position_size(
                            balance, risk_per_trade, current_price,
                            signal.get("stop_loss", current_price * 0.99),
                        )
                        entry_dt = df.index[i]
                        if hasattr(entry_dt, "to_pydatetime"):
                            entry_dt_py = entry_dt.to_pydatetime()
                        else:
                            entry_dt_py = entry_dt
                        open_trade = BacktestTrade(
                            entry_time=entry_dt,
                            exit_time=entry_dt,
                            symbol=symbol,
                            direction=signal["action"],
                            entry_price=current_price,
                            volume=volume,
                            stop_loss=signal.get("stop_loss"),
                            take_profit=signal.get("take_profit"),
                            entry_time_index=i,
                            signal_confidence=signal.get("confidence"),
                            trading_session=classify_trading_session(entry_dt_py),
                            market_regime=classify_market_regime(current_data),
                        )

                equity_curve.append(balance)
                if balance > peak_balance:
                    peak_balance = balance

            result = self._calculate_results(
                trades=trades,
                equity_curve=equity_curve,
                initial_balance=initial_balance,
                peak_balance=peak_balance,
            )

            logger.info(
                f"Backtest {symbol} {timeframe}: "
                f"{result.total_trades} trades, "
                f"Win rate: {result.win_rate:.1%}, "
                f"Net profit: ${result.net_profit:.2f}, "
                f"Sharpe: {result.sharpe_ratio:.2f}"
            )

        except Exception as e:
            logger.error(f"Backtest failed: {e}")
            result.net_profit = 0
            result.error_message = str(e)

        return result

    async def _load_historical_data(
        self, symbol: str, timeframe: str, start_date: datetime, end_date: datetime
    ) -> pd.DataFrame | None:
        total_bars = self._estimate_bars(timeframe, start_date, end_date)
        df = await self.data_provider.get_rates(symbol, timeframe, bars=total_bars)

        if df is not None and not df.empty:
            df = df[(df.index >= pd.Timestamp(start_date)) & (df.index <= pd.Timestamp(end_date))]

        return df

    def _estimate_bars(self, timeframe: str, start: datetime, end: datetime) -> int:
        hours_map = {"1m": 1 / 60, "5m": 5 / 60, "15m": 0.25, "30m": 0.5,
                      "1h": 1, "4h": 4, "1d": 24}
        hours = hours_map.get(timeframe, 1)
        total_hours = (end - start).total_seconds() / 3600
        return int(total_hours / hours) + 100

    def _check_exit(
        self, trade: BacktestTrade, data: pd.DataFrame, current_price: float
    ) -> bool:
        if trade.stop_loss:
            if trade.direction == "buy" and current_price <= trade.stop_loss:
                return True
            if trade.direction == "sell" and current_price >= trade.stop_loss:
                return True

        if trade.take_profit:
            if trade.direction == "buy" and current_price >= trade.take_profit:
                return True
            if trade.direction == "sell" and current_price <= trade.take_profit:
                return True

        return False

    def _calculate_pnl(self, trade: BacktestTrade, exit_price: float) -> float:
        if trade.direction == "buy":
            return (exit_price - trade.entry_price) * trade.volume * 100000
        else:
            return (trade.entry_price - exit_price) * trade.volume * 100000

    def _calculate_position_size(
        self, balance: float, risk_percent: float, price: float, stop_loss: float
    ) -> float:
        risk_amount = balance * (risk_percent / 100)
        sl_distance = abs(price - stop_loss)
        if sl_distance <= 0:
            return 0.01
        size = risk_amount / (sl_distance * 100000)
        return max(0.01, round(size, 2))

    def _calculate_results(
        self,
        trades: list[BacktestTrade],
        equity_curve: list[float],
        initial_balance: float,
        peak_balance: float,
    ) -> BacktestResult:
        result = BacktestResult()
        result.trades = trades
        result.total_trades = len(trades)

        if not trades:
            result.final_balance = initial_balance
            result.equity_curve = equity_curve
            return result

        winning = [t for t in trades if t.profit_loss > 0]
        losing = [t for t in trades if t.profit_loss <= 0]

        result.winning_trades = len(winning)
        result.losing_trades = len(losing)
        result.win_rate = len(winning) / len(trades) if trades else 0
        result.total_profit = sum(t.profit_loss for t in winning)
        result.total_loss = abs(sum(t.profit_loss for t in losing))
        result.net_profit = sum(t.profit_loss for t in trades)

        result.average_win = result.total_profit / len(winning) if winning else 0
        result.average_loss = result.total_loss / len(losing) if losing else 0
        result.largest_win = max((t.profit_loss for t in winning), default=0)
        result.largest_loss = min((t.profit_loss for t in losing), default=0)
        result.average_bars_held = np.mean([t.bars_held for t in trades]) if trades else 0

        result.profit_factor = (
            result.total_profit / result.total_loss
            if result.total_loss > 0
            else float("inf")
        )
        result.expected_payoff = result.net_profit / len(trades) if trades else 0

        result.final_balance = initial_balance + result.net_profit
        result.total_return = result.net_profit
        result.total_return_percent = (result.net_profit / initial_balance) * 100

        if result.total_loss > 0 and result.win_rate > 0:
            result.kelly_criterion = result.win_rate - (
                (1 - result.win_rate) / (result.average_win / abs(result.average_loss))
            )

        result.equity_curve = equity_curve

        running_max = np.maximum.accumulate(equity_curve)
        drawdowns = (equity_curve - running_max) / running_max * 100
        result.drawdown_curve = drawdowns.tolist()
        result.max_drawdown = abs(min(drawdowns)) if len(drawdowns) > 0 else 0
        result.max_drawdown_percent = result.max_drawdown

        returns = pd.Series(equity_curve).pct_change().dropna().values
        if len(returns) > 1:
            result.sharpe_ratio = (
                np.mean(returns) / np.std(returns) * np.sqrt(252)
                if np.std(returns) > 0 else 0
            )
            downside_returns = returns[returns < 0]
            result.sortino_ratio = (
                np.mean(returns) / np.std(downside_returns) * np.sqrt(252)
                if len(downside_returns) > 0 and np.std(downside_returns) > 0
                else 0
            )

        if result.max_drawdown > 0:
            result.calmar_ratio = (
                result.total_return_percent / result.max_drawdown
                if result.max_drawdown > 0 else 0
            )
            result.recovery_factor = (
                abs(result.net_profit / result.max_drawdown)
                if result.max_drawdown > 0 else 0
            )

        if result.win_rate > 0 and result.average_loss > 0:
            r = result.average_win / result.average_loss if result.average_loss > 0 else 0
            p = result.win_rate
            risk_of_ruin = ((1 - p) / p) ** (1 / r) if p > 0 and r > 0 else 1
            result.risk_of_ruin = min(1.0, max(0.0, risk_of_ruin))

        return result
