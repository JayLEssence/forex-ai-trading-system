from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from loguru import logger


@dataclass
class PositionSizingConfig:
    max_risk_per_trade_pct: float = 1.0
    max_risk_per_trade_abs: float = 100.0
    max_exposure_per_symbol_pct: float = 5.0
    max_total_exposure_pct: float = 20.0
    base_lot_size: float = 0.01
    min_lot_size: float = 0.01
    max_lot_size: float = 10.0
    lot_step: float = 0.01
    kelly_fraction: float = 0.25
    confidence_scaling_enabled: bool = True
    edge_scaling_enabled: bool = True
    atr_scaling_enabled: bool = True


@dataclass
class SizingResult:
    lot_size: float
    risk_amount: float
    risk_percent: float
    confidence_multiplier: float = 1.0
    edge_multiplier: float = 1.0
    atr_multiplier: float = 1.0
    kelly_multiplier: float = 1.0
    base_lot: float = 0.0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lot_size": self.lot_size,
            "risk_amount": self.risk_amount,
            "risk_percent": self.risk_percent,
            "confidence_multiplier": self.confidence_multiplier,
            "edge_multiplier": self.edge_multiplier,
            "atr_multiplier": self.atr_multiplier,
            "kelly_multiplier": self.kelly_multiplier,
            "base_lot": self.base_lot,
            "warnings": self.warnings,
        }


class PositionSizingEngine:
    def __init__(self, config: PositionSizingConfig | None = None):
        self._config = config or PositionSizingConfig()

    @property
    def config(self) -> PositionSizingConfig:
        return self._config

    def calculate(
        self,
        *,
        account_balance: float,
        symbol: str = "",
        atr: float | None = None,
        confidence: float = 0.5,
        edge_score: int = 50,
        risk_multiplier: float = 1.0,
        pip_value: float | None = None,
    ) -> SizingResult:
        warnings: list[str] = []
        base_lot = self._config.base_lot_size

        lot_size = base_lot
        confidence_mult = 1.0
        edge_mult = 1.0
        atr_mult = 1.0
        kelly_mult = 1.0

        risk_per_trade = account_balance * (self._config.max_risk_per_trade_pct / 100.0)
        risk_per_trade = min(risk_per_trade, self._config.max_risk_per_trade_abs)

        if self._config.confidence_scaling_enabled:
            confidence_mult = self._scale_confidence(confidence)
            logger.debug(f"Confidence multiplier: {confidence_mult:.2f} (confidence={confidence})")

        if self._config.edge_scaling_enabled:
            edge_mult = self._scale_edge(edge_score)
            logger.debug(f"Edge multiplier: {edge_mult:.2f} (edge={edge_score})")

        if self._config.atr_scaling_enabled and atr is not None and atr > 0:
            atr_mult = self._scale_atr(atr)
            logger.debug(f"ATR multiplier: {atr_mult:.2f} (atr={atr})")

        kelly_mult = self._kelly_criterion(confidence)
        kelly_mult = min(kelly_mult * self._config.kelly_fraction, 1.0)

        lot_size = (
            base_lot
            * confidence_mult
            * edge_mult
            * atr_mult
            * kelly_mult
            * risk_multiplier
        )

        lot_size = round(lot_size / self._config.lot_step) * self._config.lot_step
        lot_size = max(self._config.min_lot_size, min(lot_size, self._config.max_lot_size))

        risk_amount = risk_per_trade * risk_multiplier
        lot_size_from_risk = self._lot_size_from_risk(
            risk_amount, account_balance, pip_value
        )
        lot_size = min(lot_size, lot_size_from_risk)

        lot_size = max(self._config.min_lot_size, lot_size)

        risk_pct = (risk_amount / account_balance * 100) if account_balance > 0 else 0.0

        if lot_size >= self._config.max_lot_size:
            warnings.append(f"Lot size capped at {self._config.max_lot_size}")
        if confidence < 0.3:
            warnings.append(f"Low confidence ({confidence:.2f})")

        logger.info(
            f"Position sizing: {lot_size} lots, "
            f"risk={risk_amount:.2f} ({risk_pct:.2f}%), "
            f"multipliers=[conf={confidence_mult:.2f}, "
            f"edge={edge_mult:.2f}, atr={atr_mult:.2f}, kelly={kelly_mult:.2f}]"
        )

        return SizingResult(
            lot_size=lot_size,
            risk_amount=risk_amount,
            risk_percent=risk_pct,
            confidence_multiplier=confidence_mult,
            edge_multiplier=edge_mult,
            atr_multiplier=atr_mult,
            kelly_multiplier=kelly_mult,
            base_lot=base_lot,
            warnings=warnings,
        )

    def _scale_confidence(self, confidence: float) -> float:
        if confidence >= 0.9:
            return 1.5
        if confidence >= 0.7:
            return 1.2
        if confidence >= 0.5:
            return 1.0
        if confidence >= 0.3:
            return 0.7
        return 0.3

    def _scale_edge(self, edge_score: int) -> float:
        if edge_score >= 80:
            return 1.3
        if edge_score >= 60:
            return 1.1
        if edge_score >= 40:
            return 1.0
        if edge_score >= 20:
            return 0.7
        return 0.4

    def _scale_atr(self, atr: float) -> float:
        normal_atr = 0.001
        if atr <= normal_atr * 0.5:
            return 1.3
        if atr <= normal_atr * 0.8:
            return 1.1
        if atr <= normal_atr * 1.2:
            return 1.0
        if atr <= normal_atr * 2.0:
            return 0.7
        return 0.4

    def _kelly_criterion(self, win_probability: float) -> float:
        if win_probability <= 0.5:
            return 0.0
        return (win_probability * 2 - 1)

    def _lot_size_from_risk(
        self, risk_amount: float, account_balance: float, pip_value: float | None
    ) -> float:
        if pip_value is None or pip_value <= 0:
            pip_value = 10.0
        stop_loss_pips = 30
        risk_per_lot = stop_loss_pips * pip_value
        if risk_per_lot <= 0:
            return self._config.max_lot_size
        return round(risk_amount / risk_per_lot / self._config.lot_step) * self._config.lot_step
