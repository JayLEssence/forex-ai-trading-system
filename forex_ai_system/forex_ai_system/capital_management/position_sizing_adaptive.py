from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class AdaptiveSizingConfig:
    max_risk_per_trade_pct: float = 2.0
    min_risk_per_trade_pct: float = 0.5
    unstable_risk_pct: float = 0.5
    base_lot_size: float = 0.01
    min_lot_size: float = 0.01
    max_lot_size: float = 10.0
    lot_step: float = 0.01
    stability_threshold: float = 85.0
    stability_lookback_trades: int = 20
    drawdown_risk_reduction_factor: float = 2.0
    confidence_scaling_enabled: bool = True
    edge_scaling_enabled: bool = True
    atr_scaling_enabled: bool = True
    drawdown_scaling_enabled: bool = True
    stability_scaling_enabled: bool = True
    normal_atr: float = 0.001


@dataclass
class AdaptiveSizingResult:
    lot_size: float
    risk_amount: float
    risk_percent: float
    confidence_mult: float
    edge_mult: float
    atr_mult: float
    drawdown_mult: float
    stability_mult: float
    base_lot: float
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lot_size": round(self.lot_size, 4),
            "risk_amount": round(self.risk_amount, 2),
            "risk_percent": round(self.risk_percent, 4),
            "multipliers": {
                "confidence": round(self.confidence_mult, 4),
                "edge": round(self.edge_mult, 4),
                "atr": round(self.atr_mult, 4),
                "drawdown": round(self.drawdown_mult, 4),
                "stability": round(self.stability_mult, 4),
            },
            "base_lot": round(self.base_lot, 4),
            "warnings": self.warnings,
        }


class AdaptivePositionSizer:
    def __init__(self, config: AdaptiveSizingConfig | None = None):
        self._config = config or AdaptiveSizingConfig()
        self._trade_history: list[float] = []
        self._stability_scores: list[float] = []

    def record_trade(self, profit_pct: float) -> None:
        self._trade_history.append(profit_pct)
        if len(self._trade_history) > 500:
            self._trade_history = self._trade_history[-500:]

    def record_stability(self, score: float) -> None:
        self._stability_scores.append(score)
        if len(self._stability_scores) > 200:
            self._stability_scores = self._stability_scores[-200:]

    def calculate(
        self,
        balance: float,
        atr: float = 0.001,
        edge_score: float = 50.0,
        confidence: float = 0.5,
        current_drawdown: float = 0.0,
        system_health: float = 100.0,
        position_size_pct_override: float | None = None,
    ) -> AdaptiveSizingResult:
        warnings: list[str] = []
        base_lot = self._config.base_lot_size

        risk_percent = self._config.max_risk_per_trade_pct
        if current_drawdown > 10 or self._is_unstable():
            risk_percent = self._config.unstable_risk_pct
            warnings.append("Unstable conditions: risk reduced to 0.5%")

        risk_amount = balance * (risk_percent / 100.0)

        conf_enabled = self._config.confidence_scaling_enabled
        conf_mult = self._scale_confidence(confidence) if conf_enabled else 1.0
        edge_enabled = self._config.edge_scaling_enabled
        edge_mult = self._scale_edge(edge_score) if edge_enabled else 1.0
        atr_enabled = self._config.atr_scaling_enabled
        atr_mult = self._scale_atr(atr) if atr_enabled else 1.0
        dd_enabled = self._config.drawdown_scaling_enabled
        drawdown_mult = self._scale_drawdown(current_drawdown) if dd_enabled else 1.0
        stab_enabled = self._config.stability_scaling_enabled
        stability_mult = self._scale_stability(system_health) if stab_enabled else 1.0

        if conf_mult < 0.5:
            warnings.append(f"Low confidence ({confidence}): sizing reduced")
        if drawdown_mult < 0.5:
            warnings.append(f"High drawdown ({current_drawdown:.1f}%): sizing reduced")
        if stability_mult < 0.5:
            warnings.append(f"Low stability ({system_health}): sizing reduced")
        if atr_mult < 0.5:
            warnings.append(f"High ATR ({atr}): sizing reduced")

        combined_mult = conf_mult * edge_mult * atr_mult * drawdown_mult * stability_mult
        lot = base_lot * combined_mult
        lot = round(lot / self._config.lot_step) * self._config.lot_step
        lot = max(self._config.min_lot_size, min(self._config.max_lot_size, lot))

        risk_based_lot = self._lot_size_from_risk(risk_amount, balance)
        lot = min(lot, risk_based_lot)

        result = AdaptiveSizingResult(
            lot_size=lot,
            risk_amount=risk_amount,
            risk_percent=risk_percent,
            confidence_mult=conf_mult,
            edge_mult=edge_mult,
            atr_mult=atr_mult,
            drawdown_mult=drawdown_mult,
            stability_mult=stability_mult,
            base_lot=base_lot,
            warnings=warnings,
        )
        return result

    def _scale_confidence(self, confidence: float) -> float:
        if confidence >= 0.90:
            return 1.5
        if confidence >= 0.75:
            return 1.25
        if confidence >= 0.60:
            return 1.0
        if confidence >= 0.40:
            return 0.7
        return 0.3

    def _scale_edge(self, edge_score: float) -> float:
        if edge_score >= 80:
            return 1.3
        if edge_score >= 60:
            return 1.15
        if edge_score >= 40:
            return 1.0
        if edge_score >= 20:
            return 0.7
        return 0.4

    def _scale_atr(self, atr: float) -> float:
        ratio = atr / self._config.normal_atr if self._config.normal_atr > 0 else 1.0
        if ratio <= 0.5:
            return 1.3
        if ratio <= 1.0:
            return 1.1
        if ratio <= 1.5:
            return 1.0
        if ratio <= 2.0:
            return 0.7
        return 0.4

    def _scale_drawdown(self, drawdown: float) -> float:
        if drawdown <= 3:
            return 1.0
        if drawdown <= 5:
            return 0.85
        if drawdown <= 8:
            return 0.65
        if drawdown <= 12:
            return 0.4
        return 0.2

    def _scale_stability(self, health: float) -> float:
        if health >= self._config.stability_threshold:
            return 1.0
        if health >= 70:
            return 0.8
        if health >= 50:
            return 0.5
        if health >= 30:
            return 0.25
        return 0.1

    def _is_unstable(self) -> bool:
        if len(self._stability_scores) < self._config.stability_lookback_trades:
            return False
        recent = self._stability_scores[-self._config.stability_lookback_trades:]
        return sum(recent) / len(recent) < self._config.stability_threshold

    def _lot_size_from_risk(
        self, risk_amount: float, balance: float, pip_value: float | None = None,
    ) -> float:
        if pip_value is None:
            pip_value = balance * 0.0001
        stop_loss_pips = 30.0
        if pip_value <= 0 or stop_loss_pips <= 0:
            return self._config.max_lot_size
        return risk_amount / (stop_loss_pips * pip_value)

    def update_config(self, **kwargs: Any) -> None:
        for key, value in kwargs.items():
            if hasattr(self._config, key):
                setattr(self._config, key, value)

    def reset(self) -> None:
        self._trade_history.clear()
        self._stability_scores.clear()
        logger.info("AdaptivePositionSizer reset")
