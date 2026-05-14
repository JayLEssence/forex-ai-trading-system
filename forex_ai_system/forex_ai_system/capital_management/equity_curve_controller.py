from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class EquityRegime(StrEnum):
    HEALTHY_GROWTH = "HEALTHY_GROWTH"
    STAGNATION = "STAGNATION"
    SHARP_DRAWDOWN = "SHARP_DRAWDOWN"
    VOLATILITY_CLUSTERING = "VOLATILITY_CLUSTERING"
    STEADY_ACCUMULATION = "STEADY_ACCUMULATION"
    UNKNOWN = "UNKNOWN"


@dataclass
class EquityCurveState:
    regime: EquityRegime
    slope: float
    volatility: float
    consecutive_losses: int
    peak_equity: float
    current_equity: float
    drawdown_from_peak: float
    sharpe_ratio_rolling: float
    regime_duration_trades: int
    recommendation: str = ""
    alerts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "regime": self.regime.value,
            "slope": round(self.slope, 6),
            "volatility": round(self.volatility, 6),
            "consecutive_losses": self.consecutive_losses,
            "peak_equity": round(self.peak_equity, 2),
            "current_equity": round(self.current_equity, 2),
            "drawdown_from_peak": round(self.drawdown_from_peak, 4),
            "sharpe_ratio_rolling": round(self.sharpe_ratio_rolling, 4),
            "regime_duration_trades": self.regime_duration_trades,
            "recommendation": self.recommendation,
            "alerts": self.alerts,
        }


class EquityCurveControlSystem:
    def __init__(self, window_size: int = 50):
        self._window_size = window_size
        self._equity_history: list[float] = []
        self._trade_history: list[float] = []
        self._peak_equity: float = 0.0
        self._regime_history: list[tuple[int, EquityRegime]] = []
        self._current_regime = EquityRegime.UNKNOWN
        self._regime_start_trade: int = 0
        self._consecutive_losses: int = 0

    def record_equity(self, equity: float) -> None:
        self._equity_history.append(equity)
        if len(self._equity_history) > self._window_size * 3:
            self._equity_history = self._equity_history[-self._window_size * 3:]
        if equity > self._peak_equity:
            self._peak_equity = equity

    def record_trade(self, profit_pct: float, equity_after: float) -> None:
        self._trade_history.append(profit_pct)
        if len(self._trade_history) > self._window_size * 3:
            self._trade_history = self._trade_history[-self._window_size * 3:]
        self._equity_history.append(equity_after)
        if len(self._equity_history) > self._window_size * 3:
            self._equity_history = self._equity_history[-self._window_size * 3:]
        if equity_after > self._peak_equity:
            self._peak_equity = equity_after
        if profit_pct < 0:
            self._consecutive_losses += 1
        else:
            self._consecutive_losses = 0

    def analyze(self) -> EquityCurveState:
        alerts: list[str] = []
        equity = self._equity_history[-1] if self._equity_history else 0.0
        peak = self._peak_equity if self._peak_equity > 0 else equity
        drawdown = ((peak - equity) / peak * 100.0) if peak > 0 else 0.0

        slope = self._compute_slope()
        vol = self._compute_volatility()
        sharpe = self._compute_rolling_sharpe()
        regime = self._detect_regime(slope, vol, drawdown, self._consecutive_losses)
        total_trades = len(self._trade_history)
        regime_duration = total_trades - self._regime_start_trade

        if regime != self._current_regime:
            self._regime_history.append((total_trades, regime))
            self._current_regime = regime
            self._regime_start_trade = total_trades
            logger.info("Equity regime changed to %s", regime.value)

        recommendation = self._get_recommendation(regime, drawdown, slope)
        if regime == EquityRegime.SHARP_DRAWDOWN:
            alerts.append(f"Sharp drawdown detected: {drawdown:.1f}%")
        if regime == EquityRegime.VOLATILITY_CLUSTERING:
            alerts.append(f"Volatility clustering detected: σ={vol:.6f}")
        if self._consecutive_losses >= 5:
            alerts.append(f"High consecutive losses: {self._consecutive_losses}")
        if drawdown > 10:
            alerts.append(f"Drawdown above 10%: {drawdown:.1f}%")

        return EquityCurveState(
            regime=regime,
            slope=slope,
            volatility=vol,
            consecutive_losses=self._consecutive_losses,
            peak_equity=peak,
            current_equity=equity,
            drawdown_from_peak=drawdown,
            sharpe_ratio_rolling=sharpe,
            regime_duration_trades=regime_duration,
            recommendation=recommendation,
            alerts=alerts,
        )

    def _compute_slope(self) -> float:
        if len(self._equity_history) < 10:
            return 0.0
        recent = self._equity_history[-20:]
        n = len(recent)
        x = list(range(n))
        x_mean = sum(x) / n
        y_mean = sum(recent) / n
        num = sum((x[i] - x_mean) * (recent[i] - y_mean) for i in range(n))
        den = sum((x[i] - x_mean) ** 2 for i in range(n))
        return num / den if den != 0 else 0.0

    def _compute_volatility(self) -> float:
        if len(self._trade_history) < 10:
            return 0.0
        recent = self._trade_history[-20:]
        mean = sum(recent) / len(recent)
        variance = sum((r - mean) ** 2 for r in recent) / len(recent)
        return math.sqrt(variance)

    def _compute_rolling_sharpe(self) -> float:
        if len(self._trade_history) < 20:
            return 0.0
        recent = self._trade_history[-20:]
        mean = sum(recent) / len(recent)
        if mean <= 0:
            return 0.0
        variance = sum((r - mean) ** 2 for r in recent) / len(recent)
        std = math.sqrt(variance)
        return mean / std if std > 0 else 0.0

    def _detect_regime(
        self,
        slope: float,
        volatility: float,
        drawdown: float,
        consecutive_losses: int,
    ) -> EquityRegime:
        if drawdown > 8 and consecutive_losses >= 3:
            return EquityRegime.SHARP_DRAWDOWN
        if volatility > 0.02 and consecutive_losses >= 2:
            return EquityRegime.VOLATILITY_CLUSTERING
        if slope > 0 and abs(slope) > 0.001 and volatility < 0.01:
            return EquityRegime.HEALTHY_GROWTH
        if slope > 0 and volatility < 0.005:
            return EquityRegime.STEADY_ACCUMULATION
        if abs(slope) < 0.0001 and len(self._trade_history) > 20:
            return EquityRegime.STAGNATION
        return EquityRegime.UNKNOWN

    def _get_recommendation(self, regime: EquityRegime, drawdown: float, slope: float) -> str:
        if regime == EquityRegime.SHARP_DRAWDOWN:
            return "Reduce exposure by 50-75%, activate emergency risk reduction"
        if regime == EquityRegime.VOLATILITY_CLUSTERING:
            return "Reduce position sizes, tighten stop losses, prefer safe strategies"
        if regime == EquityRegime.STAGNATION:
            return "Hold current exposure, avoid increasing until trend resumes"
        if regime == EquityRegime.HEALTHY_GROWTH:
            return "Allow controlled scaling, maintain current risk parameters"
        if regime == EquityRegime.STEADY_ACCUMULATION:
            return "Gradual position size increase if other metrics align"
        return "Maintain current strategy, monitor for regime change"

    def get_risk_multiplier(self) -> float:
        state = self.analyze()
        if state.regime == EquityRegime.SHARP_DRAWDOWN:
            return 0.25
        if state.regime == EquityRegime.VOLATILITY_CLUSTERING:
            return 0.5
        if state.regime == EquityRegime.STAGNATION:
            return 0.75
        if state.regime in (EquityRegime.HEALTHY_GROWTH, EquityRegime.STEADY_ACCUMULATION):
            return 1.0
        return 0.8

    def reset(self) -> None:
        self._equity_history.clear()
        self._trade_history.clear()
        self._peak_equity = 0.0
        self._consecutive_losses = 0
        self._current_regime = EquityRegime.UNKNOWN
        self._regime_start_trade = 0
        logger.info("EquityCurveControlSystem reset")
