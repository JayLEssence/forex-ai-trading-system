from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class RollingMetrics:
    sharpe_ratio: float = 0.0
    profit_factor: float = 0.0
    win_rate: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    max_drawdown: float = 0.0
    current_drawdown: float = 0.0
    total_trades: int = 0
    consecutive_wins: int = 0
    consecutive_losses: int = 0
    expectancy: float = 0.0
    exposure_level: float = 0.0
    capital_efficiency_ratio: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "sharpe_ratio": round(self.sharpe_ratio, 4),
            "profit_factor": round(self.profit_factor, 4),
            "win_rate": round(self.win_rate, 4),
            "avg_win": round(self.avg_win, 6),
            "avg_loss": round(self.avg_loss, 6),
            "max_drawdown": round(self.max_drawdown, 4),
            "current_drawdown": round(self.current_drawdown, 4),
            "total_trades": self.total_trades,
            "consecutive_wins": self.consecutive_wins,
            "consecutive_losses": self.consecutive_losses,
            "expectancy": round(self.expectancy, 6),
            "exposure_level": round(self.exposure_level, 4),
            "capital_efficiency_ratio": round(self.capital_efficiency_ratio, 4),
        }


@dataclass
class MetricsSnapshot:
    timestamp: float
    balance: float
    equity: float
    drawdown_pct: float
    risk_of_ruin_pct: float
    rolling_metrics: RollingMetrics
    mode: str = "NORMAL"

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "balance": round(self.balance, 2),
            "equity": round(self.equity, 2),
            "drawdown_pct": round(self.drawdown_pct, 4),
            "risk_of_ruin_pct": round(self.risk_of_ruin_pct, 4),
            "mode": self.mode,
            "rolling_metrics": self.rolling_metrics.to_dict(),
        }


class CapitalMetricsTracker:
    def __init__(self, window_size: int = 50):
        self._window_size = window_size
        self._trade_results: list[float] = []
        self._balance_history: list[tuple[float, float]] = []
        self._equity_history: list[tuple[float, float]] = []
        self._peak_balance: float = 0.0
        self._peak_equity: float = 0.0
        self._max_drawdown: float = 0.0
        self._snapshots: list[MetricsSnapshot] = []
        self._max_snapshots: int = 1000

    def record_trade(self, profit_pct: float, balance: float, equity: float) -> None:
        self._trade_results.append(profit_pct)
        if len(self._trade_results) > self._window_size * 5:
            self._trade_results = self._trade_results[-self._window_size * 5:]
        now = time.time()
        self._balance_history.append((now, balance))
        self._equity_history.append((now, equity))
        if len(self._balance_history) > self._window_size * 5:
            self._balance_history = self._balance_history[-self._window_size * 5:]
            self._equity_history = self._equity_history[-self._window_size * 5:]
        if balance > self._peak_balance:
            self._peak_balance = balance
        if equity > self._peak_equity:
            self._peak_equity = equity

    def compute_rolling(self) -> RollingMetrics:
        if len(self._trade_results) < 5:
            return RollingMetrics(total_trades=len(self._trade_results))

        window = self._trade_results[-self._window_size:]
        wins = [r for r in window if r > 0]
        losses = [r for r in window if r < 0]
        total_wins = len(wins)
        total_losses = len(losses)
        total = len(window)

        win_rate = total_wins / total if total > 0 else 0.0
        avg_win = sum(wins) / total_wins if total_wins > 0 else 0.0
        avg_loss = abs(sum(losses) / total_losses) if total_losses > 0 else 0.0
        avg_trade = sum(window) / total if total > 0 else 0.0

        variance = sum((r - avg_trade) ** 2 for r in window) / total if total > 0 else 0.0
        std = math.sqrt(variance)
        sharpe = avg_trade / std if std > 0 and avg_trade > 0 else 0.0

        gross_profit = sum(w for w in wins) if wins else 0.0
        gross_loss = abs(sum(loss for loss in losses)) if losses else 0.0
        if gross_loss > 0:
            profit_factor = gross_profit / gross_loss
        elif gross_profit > 0:
            profit_factor = float("inf")
        else:
            profit_factor = 0.0

        if avg_win > 0 and avg_loss > 0:
            expectancy = win_rate * avg_win - (1 - win_rate) * avg_loss
        else:
            expectancy = 0.0

        consec_wins = 0
        consec_losses = 0
        current_wins = 0
        current_losses = 0
        for r in reversed(window):
            if r > 0:
                current_wins += 1
                current_losses = 0
            else:
                current_losses += 1
                current_wins = 0
        consec_wins = current_wins
        consec_losses = current_losses

        current_dd = self._compute_current_drawdown()
        max_dd = max(self._max_drawdown, current_dd)
        self._max_drawdown = max_dd

        exposure = self._estimate_exposure()

        efficiency = sharpe / (current_dd + 0.01) if current_dd > 0 else sharpe

        return RollingMetrics(
            sharpe_ratio=sharpe,
            profit_factor=profit_factor,
            win_rate=win_rate,
            avg_win=avg_win,
            avg_loss=avg_loss,
            max_drawdown=max_dd,
            current_drawdown=current_dd,
            total_trades=len(self._trade_results),
            consecutive_wins=consec_wins,
            consecutive_losses=consec_losses,
            expectancy=expectancy,
            exposure_level=exposure,
            capital_efficiency_ratio=efficiency,
        )

    def take_snapshot(
        self,
        balance: float,
        equity: float,
        risk_of_ruin_pct: float,
        mode: str = "NORMAL",
    ) -> MetricsSnapshot:
        rolling = self.compute_rolling()
        current_dd = self._compute_current_drawdown()
        snapshot = MetricsSnapshot(
            timestamp=time.time(),
            balance=balance,
            equity=equity,
            drawdown_pct=current_dd,
            risk_of_ruin_pct=risk_of_ruin_pct,
            rolling_metrics=rolling,
            mode=mode,
        )
        self._snapshots.append(snapshot)
        if len(self._snapshots) > self._max_snapshots:
            self._snapshots = self._snapshots[-self._max_snapshots:]
        return snapshot

    def get_snapshots(self, limit: int = 100) -> list[dict[str, Any]]:
        return [s.to_dict() for s in self._snapshots[-limit:]]

    def _compute_current_drawdown(self) -> float:
        if not self._balance_history:
            return 0.0
        current = self._balance_history[-1][1]
        peak = self._peak_balance
        if peak <= 0:
            return 0.0
        return max(0.0, (peak - current) / peak * 100.0)

    def _estimate_exposure(self) -> float:
        if not self._trade_results:
            return 0.0
        recent = self._trade_results[-20:]
        avg_abs = sum(abs(r) for r in recent) / len(recent) if recent else 0
        return min(100.0, avg_abs * 100)

    def reset(self) -> None:
        self._trade_results.clear()
        self._balance_history.clear()
        self._equity_history.clear()
        self._peak_balance = 0.0
        self._peak_equity = 0.0
        self._max_drawdown = 0.0
        self._snapshots.clear()
        logger.info("CapitalMetricsTracker reset")
