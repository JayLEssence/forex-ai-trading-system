from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from forex_ai_system.capital_management.capital_allocation import (
    CapitalAllocationEngine,
)
from forex_ai_system.capital_management.compounding_engine import CompoundingEngine
from forex_ai_system.capital_management.drawdown_protection import (
    DrawdownProtectionSystem,
    ProtectionAction,
)
from forex_ai_system.capital_management.equity_curve_controller import (
    EquityCurveControlSystem,
    EquityRegime,
)
from forex_ai_system.capital_management.metrics_tracker import CapitalMetricsTracker
from forex_ai_system.capital_management.position_sizing_adaptive import (
    AdaptivePositionSizer,
    AdaptiveSizingConfig,
)
from forex_ai_system.capital_management.regime_adjuster import (
    RegimeAwareCapitalAdjuster,
)
from forex_ai_system.capital_management.risk_of_ruin import RiskOfRuinModel
from forex_ai_system.capital_management.safety_override import (
    CapitalSafetyOverrideSystem,
)
from forex_ai_system.capital_management.strategy_weighting import StrategyCapitalWeighting

logger = logging.getLogger(__name__)


class CapitalMode(StrEnum):
    NORMAL = "NORMAL"
    CAUTIOUS = "CAUTIOUS"
    REDUCED = "REDUCED"
    SAFE_MODE = "SAFE_MODE"
    EMERGENCY = "EMERGENCY"
    RECOVERY = "RECOVERY"


@dataclass
class CapitalManagementState:
    mode: CapitalMode = CapitalMode.NORMAL
    total_balance: float = 10000.0
    total_equity: float = 10000.0
    peak_balance: float = 10000.0
    current_drawdown_pct: float = 0.0
    last_evaluation: float = 0.0
    trades_since_mode_change: int = 0
    total_trades: int = 0
    consecutive_losses: int = 0
    consecutive_wins: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "total_balance": round(self.total_balance, 2),
            "total_equity": round(self.total_equity, 2),
            "peak_balance": round(self.peak_balance, 2),
            "current_drawdown_pct": round(self.current_drawdown_pct, 4),
            "trades_since_mode_change": self.trades_since_mode_change,
            "total_trades": self.total_trades,
            "consecutive_losses": self.consecutive_losses,
            "consecutive_wins": self.consecutive_wins,
        }


class CapitalManagementOrchestrator:
    def __init__(
        self,
        initial_balance: float = 10000.0,
        eval_interval: float = 60.0,
    ):
        self._state = CapitalManagementState(
            total_balance=initial_balance,
            peak_balance=initial_balance,
        )
        self._eval_interval = eval_interval
        self._running = False
        self._eval_task: asyncio.Task | None = None

        self._ruin_model = RiskOfRuinModel()
        self._allocation = CapitalAllocationEngine(total_capital=initial_balance)
        self._position_sizer = AdaptivePositionSizer(AdaptiveSizingConfig())
        self._equity_controller = EquityCurveControlSystem()
        self._drawdown_protection = DrawdownProtectionSystem()
        self._compounding = CompoundingEngine()
        self._regime_adjuster = RegimeAwareCapitalAdjuster()
        self._strategy_weighting = StrategyCapitalWeighting()
        self._safety_override = CapitalSafetyOverrideSystem()
        self._metrics_tracker = CapitalMetricsTracker()

        self._drawdown_protection.set_initial_balance(initial_balance)

    @property
    def state(self) -> CapitalManagementState:
        return self._state

    @property
    def ruin_model(self) -> RiskOfRuinModel:
        return self._ruin_model

    @property
    def allocation(self) -> CapitalAllocationEngine:
        return self._allocation

    @property
    def position_sizer(self) -> AdaptivePositionSizer:
        return self._position_sizer

    @property
    def equity_controller(self) -> EquityCurveControlSystem:
        return self._equity_controller

    @property
    def drawdown_protection(self) -> DrawdownProtectionSystem:
        return self._drawdown_protection

    @property
    def compounding(self) -> CompoundingEngine:
        return self._compounding

    @property
    def regime_adjuster(self) -> RegimeAwareCapitalAdjuster:
        return self._regime_adjuster

    @property
    def strategy_weighting(self) -> StrategyCapitalWeighting:
        return self._strategy_weighting

    @property
    def safety_override(self) -> CapitalSafetyOverrideSystem:
        return self._safety_override

    @property
    def metrics_tracker(self) -> CapitalMetricsTracker:
        return self._metrics_tracker

    async def start(self) -> None:
        self._running = True
        self._eval_task = asyncio.create_task(self._evaluation_loop())
        logger.info("CapitalManagementOrchestrator started (interval=%ds)", self._eval_interval)

    async def stop(self) -> None:
        self._running = False
        if self._eval_task:
            self._eval_task.cancel()
            try:
                await self._eval_task
            except asyncio.CancelledError:
                pass
        logger.info("CapitalManagementOrchestrator stopped")

    def record_trade(
        self,
        profit_pct: float,
        balance: float,
        equity: float,
        strategy: str = "AI_SIGNAL_ENGINE",
        edge_score: float | None = None,
        confidence: float = 0.5,
        atr: float = 0.001,
    ) -> None:
        self._state.total_trades += 1
        self._state.trades_since_mode_change += 1
        if profit_pct > 0:
            self._state.consecutive_wins += 1
            self._state.consecutive_losses = 0
        else:
            self._state.consecutive_losses += 1
            self._state.consecutive_wins = 0

        if balance > self._state.peak_balance:
            self._state.peak_balance = balance
        self._state.total_balance = balance
        self._state.total_equity = equity
        dd = (self._state.peak_balance - balance) / self._state.peak_balance * 100.0
        self._state.current_drawdown_pct = max(0.0, dd)

        self._ruin_model.record_trade(profit_pct)
        self._position_sizer.record_trade(profit_pct)
        self._equity_controller.record_trade(profit_pct, equity)
        self._drawdown_protection.record_trade(profit_pct, balance)
        self._compounding.record_trade(profit_pct)
        self._safety_override.record_trade(profit_pct)
        self._strategy_weighting.record_trade(strategy, profit_pct, edge_score)
        self._metrics_tracker.record_trade(profit_pct, balance, equity)

    def record_price(self, price: float) -> None:
        self._regime_adjuster.record_price(price)

    def set_balance(self, balance: float) -> None:
        self._state.total_balance = balance
        self._state.total_equity = balance
        self._allocation.set_total_capital(balance)
        if balance > self._state.peak_balance:
            self._state.peak_balance = balance

    def evaluate(self) -> CapitalManagementState:
        drawdown_result = self._drawdown_protection.evaluate(self._state.total_balance)
        ruin_result = self._ruin_model.compute_ruin(self._state.total_balance)
        equity_state = self._equity_controller.analyze()
        safety_state = self._safety_override.evaluate(
            current_drawdown=self._state.current_drawdown_pct,
            risk_of_ruin_pct=ruin_result.probability_pct,
            system_health=self._compute_system_health(),
        )
        self._compounding.evaluate()
        regime = self._regime_adjuster.detect_regime()
        self._strategy_weighting.compute_weights(regime.value if regime else "UNKNOWN")
        self._regime_adjuster.get_allocation()

        if safety_state.is_active:
            new_mode = CapitalMode.EMERGENCY
        elif drawdown_result.action in (
            ProtectionAction.EMERGENCY_HALT, ProtectionAction.SAFE_MODE,
        ):
            new_mode = CapitalMode.SAFE_MODE
        elif ruin_result.probability_pct > 40 or drawdown_result.action in (
            ProtectionAction.REDUCE_75, ProtectionAction.REDUCE_100,
        ):
            new_mode = CapitalMode.REDUCED
        elif (
            ruin_result.probability_pct > 20
            or drawdown_result.action == ProtectionAction.REDUCE_50
            or equity_state.regime in (
                EquityRegime.SHARP_DRAWDOWN, EquityRegime.VOLATILITY_CLUSTERING)
        ):
            new_mode = CapitalMode.CAUTIOUS
        else:
            new_mode = CapitalMode.NORMAL

        if new_mode != self._state.mode:
            logger.info("Capital mode changed: %s -> %s", self._state.mode.value, new_mode.value)
            self._state.mode = new_mode
            self._state.trades_since_mode_change = 0

            if new_mode == CapitalMode.EMERGENCY:
                self._allocation.apply_emergency_reduction(0.5)
            elif new_mode == CapitalMode.NORMAL:
                pass

        self._state.current_drawdown_pct = self._compute_drawdown()
        self._state.last_evaluation = time.time()
        self._metrics_tracker.take_snapshot(
            balance=self._state.total_balance,
            equity=self._state.total_equity,
            risk_of_ruin_pct=ruin_result.probability_pct,
            mode=new_mode.value,
        )

        return self._state

    def get_effective_risk_per_trade(self) -> float:
        regime_risk = self._regime_adjuster.get_risk_adjustment()
        compound_mult = self._compounding.get_effective_multiplier()
        equity_mult = self._equity_controller.get_risk_multiplier()

        if self._state.mode == CapitalMode.EMERGENCY:
            return 0.0
        if self._state.mode == CapitalMode.SAFE_MODE:
            return 0.25
        if self._state.mode == CapitalMode.REDUCED:
            return 0.5
        if self._state.mode == CapitalMode.CAUTIOUS:
            return 0.75

        base = 2.0
        return base * regime_risk * compound_mult * equity_mult

    def get_effective_lot_size(
        self,
        atr: float = 0.001,
        edge_score: float = 50.0,
        confidence: float = 0.5,
    ) -> dict[str, Any]:
        risk_pct = self.get_effective_risk_per_trade()
        sizing_result = self._position_sizer.calculate(
            balance=self._state.total_balance,
            atr=atr,
            edge_score=edge_score,
            confidence=confidence,
            current_drawdown=self._state.current_drawdown_pct,
            system_health=self._compute_system_health(),
        )
        return {
            "lot_size": sizing_result.lot_size,
            "risk_percent": risk_pct,
            "risk_amount": self._state.total_balance * (risk_pct / 100.0),
            "sizing_details": sizing_result.to_dict(),
        }

    def get_comprehensive_status(self) -> dict[str, Any]:
        ruin = self._ruin_model.compute_ruin(self._state.total_balance)
        equity_state = self._equity_controller.analyze()
        regime = self._regime_adjuster.detect_regime()
        rolling = self._metrics_tracker.compute_rolling()
        safety = self._safety_override.get_state()
        drawdown_prot = self._drawdown_protection.evaluate(self._state.total_balance)

        return {
            "state": self._state.to_dict(),
            "risk_of_ruin": ruin.to_dict(),
            "equity_curve": equity_state.to_dict(),
            "market_regime": regime.value if regime else "UNKNOWN",
            "regime_allocation": self._regime_adjuster.get_allocation().to_dict(),
            "rolling_metrics": rolling.to_dict(),
            "safety_override": safety.to_dict(),
            "drawdown_protection": drawdown_prot.to_dict(),
            "capital_allocation": self._allocation.get_summary(),
            "compounding": self._compounding.get_state().to_dict(),
            "strategy_weights": self._strategy_weighting.get_summary(),
            "effective_risk_pct": self.get_effective_risk_per_trade(),
        }

    def reset_all(self) -> None:
        self._ruin_model.reset()
        self._position_sizer.reset()
        self._equity_controller.reset()
        self._drawdown_protection.reset()
        self._compounding.reset()
        self._regime_adjuster.reset()
        self._strategy_weighting.reset()
        self._safety_override.reset()
        self._metrics_tracker.reset()
        self._state = CapitalManagementState(
            total_balance=self._state.total_balance,
            peak_balance=self._state.total_balance,
        )
        self._allocation.restore_normal()
        self._drawdown_protection.set_initial_balance(self._state.total_balance)
        logger.info("CapitalManagementOrchestrator reset")

    def _compute_system_health(self) -> float:
        ruin = self._ruin_model.compute_ruin(self._state.total_balance)
        health = 100.0 - ruin.probability_pct
        if self._state.current_drawdown_pct > 10:
            health -= (self._state.current_drawdown_pct - 10) * 2
        if self._state.consecutive_losses > 3:
            health -= (self._state.consecutive_losses - 3) * 5
        return max(0.0, min(100.0, health))

    def _compute_drawdown(self) -> float:
        if self._state.peak_balance <= 0:
            return 0.0
        dd = (self._state.peak_balance - self._state.total_balance)
        return max(0.0, dd / self._state.peak_balance * 100.0)

    async def _evaluation_loop(self) -> None:
        while self._running:
            try:
                self.evaluate()
                await asyncio.sleep(self._eval_interval)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Capital evaluation loop error")
                await asyncio.sleep(self._eval_interval)
