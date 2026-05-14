from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.analytics.attribution_report import MARKET_REGIME_RANGING
from forex_ai_system.analytics.live_strategy_optimizer import (
    TradeOutcome,
    live_strategy_optimizer,
)
from forex_ai_system.analytics.live_validation_engine import LiveValidationEngine
from forex_ai_system.analytics.meta_strategy_engine import (
    Strategy,
    StrategyDecision,
    meta_strategy_engine,
)
from forex_ai_system.backtesting.engine import (
    classify_market_regime,
    classify_trading_session,
)
from forex_ai_system.market_data import DataProviderFactory

BRAIN_STRATEGIES = [
    Strategy.AI_SIGNAL_ENGINE.value,
    Strategy.SMA_CROSSOVER.value,
    Strategy.RSI_STRATEGY.value,
    Strategy.BOLLINGER_MEAN_REVERSION.value,
]

MAX_MEMORY_TRADES = 1000
MAX_CONSECUTIVE_LOSSES = 5
MAX_DRAWDOWN_PCT = 25.0
VOLATILITY_SPIKE_THRESHOLD = 0.003
MAX_SPREAD_PCT = 0.0005
REGIME_INSTABILITY_WINDOW = 10


@dataclass
class AutonomousDecision:
    symbol: str
    timestamp: datetime
    selected_strategy: str
    direction: str
    confidence: float
    edge_score: int
    strategy_weight_snapshot: dict[str, Any]
    market_context: dict[str, Any]
    reason: str
    fallback_used: bool
    learning_adjustment_applied: bool
    risk_check_passed: bool
    execution_trace: list[str] = field(default_factory=list)


@dataclass
class GlobalMemory:
    trades: list[dict[str, Any]] = field(default_factory=list)
    regime_history: list[str] = field(default_factory=list)
    strategy_performance: dict[str, dict[str, Any]] = field(default_factory=dict)
    edge_outcome_matrix: dict[str, dict[str, int]] = field(default_factory=dict)
    consecutive_losses: int = 0
    peak_balance: float = 10000.0
    current_balance: float = 10000.0

    def add_trade(self, trade: dict[str, Any]) -> None:
        self.trades.append(trade)
        if len(self.trades) > MAX_MEMORY_TRADES:
            self.trades.pop(0)

    def add_regime(self, regime: str) -> None:
        self.regime_history.append(regime)
        if len(self.regime_history) > REGIME_INSTABILITY_WINDOW * 10:
            self.regime_history = self.regime_history[-REGIME_INSTABILITY_WINDOW * 10:]


@dataclass
class SafetyGateResult:
    passed: bool
    checks: dict[str, bool]
    reasons: list[str]


class AutonomousBrain:
    def __init__(
        self,
        signal_generator: Any = None,
        risk_manager: Any = None,
        validation_engine: Any | None = None,
        data_provider: Any | None = None,
    ) -> None:
        self._signal_generator = signal_generator
        self._risk_manager = risk_manager
        self._validation_engine = validation_engine or LiveValidationEngine()
        self._data_provider = data_provider or DataProviderFactory.create_provider()
        self._memory = GlobalMemory()
        self._decision_history: list[AutonomousDecision] = []
        self._step_count: int = 0
        self._closed_loop_count: int = 0
        self._loop_enabled: bool = True
        self._last_sync: datetime | None = None

    async def step(
        self,
        symbol: str,
        timeframe: str = "1h",
        *,
        override_regime: str | None = None,
        override_session: str | None = None,
        override_price: float | None = None,
        skip_safety: bool = False,
    ) -> AutonomousDecision:
        self._step_count += 1
        trace: list[str] = []
        trace.append(f"Step #{self._step_count} started for {symbol} {timeframe}")

        data = await self._fetch_data(symbol, timeframe)
        trace.append(f"Data fetched: {len(data) if data is not None else 0} bars")

        regime = override_regime or self._detect_regime(data)
        session = override_session or self._detect_session()
        price = override_price or (data["close"].iloc[-1] if data is not None else 1.0)
        trace.append(f"Context: regime={regime}, session={session}, price={price}")

        self._memory.add_regime(regime)

        if not skip_safety:
            safety = await self._check_safety_gates(symbol, regime, session, price)
            trace.append(f"Safety: passed={safety.passed}, checks={safety.checks}")
            if not safety.passed:
                return self._build_safe_fallback(
                    symbol, regime, session, price, trace, safety
                )

        prediction = await self._run_prediction(symbol, timeframe, data)
        trace.append(
            f"Prediction: dir={prediction.get('direction')}, "
            f"conf={prediction.get('confidence', 0):.2f}, "
            f"edge={prediction.get('edge_score', 0)}"
        )

        edge_score = prediction.get("edge_score", 50)
        volatility = prediction.get("volatility")
        spread = prediction.get("spread")

        strategy_decision: StrategyDecision = meta_strategy_engine.select_strategy(
            symbol,
            trading_session=session,
            market_regime=regime,
            edge_score=edge_score,
            volatility=volatility,
            spread=spread,
        )
        trace.append(
            f"MetaStrategy: selected={strategy_decision.selected_strategy}, "
            f"confidence={strategy_decision.confidence}, "
            f"fallback={strategy_decision.fallback_used}"
        )

        live_strategy_optimizer.update_weights(symbol=symbol)
        trace.append("StrategyOptimizer: weights updated")
        self._sync_optimizer_to_meta()

        direction = self._determine_direction(prediction, strategy_decision)
        trace.append(f"Direction: {direction}")

        decision = AutonomousDecision(
            symbol=symbol,
            timestamp=datetime.now(UTC),
            selected_strategy=strategy_decision.selected_strategy,
            direction=direction,
            confidence=strategy_decision.confidence,
            edge_score=edge_score,
            strategy_weight_snapshot={
                "global": live_strategy_optimizer.get_weights()["global"],
                "meta_selected": strategy_decision.selected_strategy,
                "meta_confidence": strategy_decision.confidence,
            },
            market_context={
                "regime": regime,
                "session": session,
                "volatility": volatility,
                "spread": spread,
                "price": price,
            },
            reason=strategy_decision.reason,
            fallback_used=strategy_decision.fallback_used,
            learning_adjustment_applied=self._closed_loop_count > 0,
            risk_check_passed=safety.passed if not skip_safety else True,
            execution_trace=trace,
        )
        self._decision_history.append(decision)
        return decision

    async def record_outcome(
        self,
        decision: AutonomousDecision,
        *,
        win: bool,
        profit_loss: float,
        sharpe_contrib: float = 0.0,
        drawdown_pct: float = 0.0,
    ) -> None:
        self._closed_loop_count += 1

        trade_record = {
            "symbol": decision.symbol,
            "timestamp": datetime.now(UTC),
            "strategy": decision.selected_strategy,
            "direction": decision.direction,
            "win": win,
            "profit_loss": profit_loss,
            "regime": decision.market_context["regime"],
            "session": decision.market_context["session"],
            "edge_score": decision.edge_score,
            "sharpe_contrib": sharpe_contrib,
            "drawdown_pct": drawdown_pct,
        }
        self._memory.add_trade(trade_record)

        if win:
            self._memory.consecutive_losses = 0
            self._memory.current_balance += profit_loss
        else:
            self._memory.consecutive_losses += 1
            self._memory.current_balance += profit_loss
        if self._memory.current_balance > self._memory.peak_balance:
            self._memory.peak_balance = self._memory.current_balance

        strat = decision.selected_strategy
        perf = self._memory.strategy_performance.setdefault(strat, {
            "trades": 0, "wins": 0, "total_pl": 0.0,
        })
        perf["trades"] += 1
        if win:
            perf["wins"] += 1
        perf["total_pl"] += profit_loss

        edge_bucket = self._classify_edge_bucket(decision.edge_score)
        outcome_key = "win" if win else "loss"
        default_matrix = {"win": 0, "loss": 0, "total": 0}
        matrix = self._memory.edge_outcome_matrix.setdefault(edge_bucket, default_matrix)
        matrix[outcome_key] += 1
        matrix["total"] += 1

        outcome = TradeOutcome.from_meta_result(
            strategy=decision.selected_strategy,
            symbol=decision.symbol,
            win=win,
            profit_loss=profit_loss,
            regime=decision.market_context["regime"],
            session=decision.market_context["session"],
            edge=decision.edge_score,
        )
        live_strategy_optimizer.record_outcome(outcome)

        logger.info(
            f"Brain outcome: {decision.symbol} {decision.selected_strategy} "
            f"{'WIN' if win else 'LOSS'} P/L={profit_loss:.2f} "
            f"(close #{self._closed_loop_count})"
        )

    async def run_closed_loop(
        self,
        symbol: str,
        num_steps: int = 10,
        timeframe: str = "1h",
        *,
        outcomes: list[dict[str, Any]] | None = None,
    ) -> list[AutonomousDecision]:
        results: list[AutonomousDecision] = []
        for i in range(num_steps):
            decision = await self.step(symbol, timeframe=timeframe)
            results.append(decision)

            if outcomes and i < len(outcomes):
                o = outcomes[i]
                await self.record_outcome(
                    decision,
                    win=o.get("win", True),
                    profit_loss=o.get("profit_loss", 0.0),
                    sharpe_contrib=o.get("sharpe_contrib", 0.0),
                    drawdown_pct=o.get("drawdown_pct", 0.0),
                )

        self._last_sync = datetime.now(UTC)
        return results

    async def _fetch_data(self, symbol: str, timeframe: str) -> Any:
        try:
            return await self._data_provider.get_rates(symbol, timeframe, 200)
        except Exception:
            return None

    def _detect_regime(self, data: Any) -> str:
        if data is not None and hasattr(data, "empty") and not data.empty:
            return classify_market_regime(data)
        return MARKET_REGIME_RANGING

    def _detect_session(self) -> str:
        return classify_trading_session(datetime.now(UTC))

    async def _run_prediction(
        self, symbol: str, timeframe: str, data: Any
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "direction": "neutral",
            "confidence": 0.5,
            "edge_score": 50,
            "volatility": None,
            "spread": None,
        }
        if self._signal_generator is None:
            return result
        try:
            signal = await self._signal_generator.generate_signal(
                symbol, timeframe, use_ml=True, use_sentiment=True
            )
            if signal is not None:
                result["direction"] = getattr(signal, "direction", "neutral")
                result["confidence"] = getattr(signal, "confidence", 0.5)
                result["edge_score"] = getattr(signal, "edge_strength_score", 50)
                result["volatility"] = getattr(signal, "volatility", None)
                result["spread"] = getattr(signal, "spread", None)
                await self._validation_engine.capture_signal(
                    signal, symbol, timeframe
                )
        except Exception as e:
            logger.warning(f"Brain prediction failed for {symbol}: {e}")
        return result

    async def _check_safety_gates(
        self, symbol: str, regime: str, session: str, price: float
    ) -> SafetyGateResult:
        checks: dict[str, bool] = {}
        reasons: list[str] = []

        dd_check = self._check_drawdown()
        checks["drawdown"] = dd_check
        if not dd_check:
            reasons.append(f"drawdown exceeds {MAX_DRAWDOWN_PCT}%")

        loss_check = self._check_consecutive_losses()
        checks["consecutive_losses"] = loss_check
        if not loss_check:
            reasons.append(f"{self._memory.consecutive_losses} consecutive losses")

        vol_check = await self._check_volatility(symbol)
        checks["volatility"] = vol_check
        if not vol_check:
            reasons.append("volatility spike detected")

        spread_check = await self._check_spread(symbol)
        checks["spread"] = spread_check
        if not spread_check:
            reasons.append("spread too wide")

        broker_check = await self._check_broker()
        checks["broker"] = broker_check
        if not broker_check:
            reasons.append("broker unavailable")

        regime_check = self._check_regime_stability(regime)
        checks["regime_stability"] = regime_check
        if not regime_check:
            reasons.append("regime instability detected")

        risk_check = await self._check_risk_rules(symbol, price, regime)
        checks["risk_rules"] = risk_check
        if not risk_check:
            reasons.append("risk rules rejected")

        all_passed = all(checks.values())
        return SafetyGateResult(passed=all_passed, checks=checks, reasons=reasons)

    def _check_drawdown(self) -> bool:
        if self._memory.peak_balance <= 0:
            return True
        dd = (
            (self._memory.peak_balance - self._memory.current_balance)
            / self._memory.peak_balance
            * 100
        )
        return dd < MAX_DRAWDOWN_PCT

    def _check_consecutive_losses(self) -> bool:
        return self._memory.consecutive_losses < MAX_CONSECUTIVE_LOSSES

    async def _check_volatility(self, symbol: str) -> bool:
        try:
            tick = await self._data_provider.get_tick(symbol)
            if tick is None:
                return True
            ask = tick.get("ask", 0)
            bid = tick.get("bid", 0)
            if ask <= 0 or bid <= 0:
                return True
            spread_pct = abs(ask - bid) / ((ask + bid) / 2)
            return spread_pct < VOLATILITY_SPIKE_THRESHOLD
        except Exception:
            return True

    async def _check_spread(self, symbol: str) -> bool:
        try:
            tick = await self._data_provider.get_tick(symbol)
            if tick is None:
                return True
            ask = tick.get("ask", 0)
            bid = tick.get("bid", 0)
            if ask <= 0 or bid <= 0:
                return True
            spread_pct = abs(ask - bid) / ((ask + bid) / 2)
            return spread_pct < MAX_SPREAD_PCT
        except Exception:
            return True

    async def _check_broker(self) -> bool:
        try:
            return bool(await self._data_provider.health_check())
        except Exception:
            return False

    def _check_regime_stability(self, current_regime: str) -> bool:
        recent = self._memory.regime_history[-REGIME_INSTABILITY_WINDOW:]
        if len(recent) < REGIME_INSTABILITY_WINDOW:
            return True
        unique = len(set(recent))
        return unique <= 3

    async def _check_risk_rules(
        self, symbol: str, price: float, regime: str
    ) -> bool:
        if self._risk_manager is None:
            return True
        try:
            result = await self._risk_manager.validate_trade(
                symbol=symbol,
                direction="buy",
                volume=0.01,
                price=price,
                user_id=0,
                account_id=0,
            )
            if isinstance(result, dict):
                return result.get("allowed", True)
            return True
        except Exception:
            return True

    def _determine_direction(
        self, prediction: dict[str, Any], strategy_decision: StrategyDecision
    ) -> str:
        pred_dir = prediction.get("direction", "neutral")
        if pred_dir == "neutral":
            return "FLAT"
        direction = pred_dir.upper()
        if direction not in ("UP", "DOWN"):
            return "FLAT"
        return direction

    def _build_safe_fallback(
        self,
        symbol: str,
        regime: str,
        session: str,
        price: float,
        trace: list[str],
        safety: SafetyGateResult,
    ) -> AutonomousDecision:
        fallback_reason = (
            f"Safety gates blocked: {'; '.join(safety.reasons)} | "
            f"Forced fallback to {Strategy.SMA_CROSSOVER.value}"
        )
        trace.append(f"SAFETY BLOCKED: {fallback_reason}")
        decision = AutonomousDecision(
            symbol=symbol,
            timestamp=datetime.now(UTC),
            selected_strategy=Strategy.SMA_CROSSOVER.value,
            direction="FLAT",
            confidence=40.0,
            edge_score=0,
            strategy_weight_snapshot={
                "global": live_strategy_optimizer.get_weights()["global"],
                "meta_selected": Strategy.SMA_CROSSOVER.value,
                "meta_confidence": 40.0,
            },
            market_context={
                "regime": regime,
                "session": session,
                "volatility": None,
                "spread": None,
                "price": price,
            },
            reason=fallback_reason,
            fallback_used=True,
            learning_adjustment_applied=False,
            risk_check_passed=False,
            execution_trace=trace,
        )
        self._decision_history.append(decision)
        return decision

    def _sync_optimizer_to_meta(self) -> None:
        live_strategy_optimizer.sync_to_meta_engine(meta_strategy_engine)
        self._last_sync = datetime.now(UTC)

    def _classify_edge_bucket(self, edge_score: int) -> str:
        if edge_score >= 80:
            return "high"
        if edge_score >= 50:
            return "medium"
        return "low"

    def get_state(self) -> dict[str, Any]:
        optimizer_weights = live_strategy_optimizer.get_weights()
        memory_stats = {
            "total_trades": len(self._memory.trades),
            "regime_history_length": len(self._memory.regime_history),
            "consecutive_losses": self._memory.consecutive_losses,
            "current_balance": round(self._memory.current_balance, 2),
            "peak_balance": round(self._memory.peak_balance, 2),
            "drawdown_pct": round(
                (
                    (self._memory.peak_balance - self._memory.current_balance)
                    / self._memory.peak_balance * 100
                ) if self._memory.peak_balance > 0 else 0, 2
            ),
        }
        return {
            "step_count": self._step_count,
            "closed_loop_count": self._closed_loop_count,
            "loop_enabled": self._loop_enabled,
            "last_sync": self._last_sync.isoformat() if self._last_sync else None,
            "memory": memory_stats,
            "weights": optimizer_weights,
            "total_decisions": len(self._decision_history),
        }

    def get_performance(self) -> dict[str, Any]:
        perf = {}
        for strat, info in self._memory.strategy_performance.items():
            wr = info["wins"] / info["trades"] if info["trades"] > 0 else 0
            perf[strat] = {
                "trades": info["trades"],
                "wins": info["wins"],
                "win_rate": round(wr, 4),
                "total_pl": round(info["total_pl"], 2),
            }

        edge_calibration = {}
        for bucket, matrix in self._memory.edge_outcome_matrix.items():
            wr = matrix["win"] / matrix["total"] if matrix["total"] > 0 else 0
            edge_calibration[bucket] = {
                "total": matrix["total"],
                "win": matrix["win"],
                "loss": matrix["loss"],
                "win_rate": round(wr, 4),
            }

        return {
            "total_steps": self._step_count,
            "closed_loops": self._closed_loop_count,
            "strategy_performance": perf,
            "edge_calibration": edge_calibration,
            "memory_usage": len(self._memory.trades),
            "loop_enabled": self._loop_enabled,
        }

    def get_decision_history(self, limit: int = 100) -> list[dict[str, Any]]:
        history = self._decision_history[-limit:] if limit > 0 else self._decision_history
        return [
            {
                "symbol": d.symbol,
                "timestamp": d.timestamp.isoformat(),
                "selected_strategy": d.selected_strategy,
                "direction": d.direction,
                "confidence": d.confidence,
                "edge_score": d.edge_score,
                "fallback_used": d.fallback_used,
                "risk_check_passed": d.risk_check_passed,
                "reason": d.reason,
            }
            for d in history
        ]

    def reset_memory(self) -> None:
        self._memory = GlobalMemory()
        self._decision_history.clear()
        self._step_count = 0
        self._closed_loop_count = 0
        logger.info("AutonomousBrain memory reset")

    def set_loop_enabled(self, enabled: bool) -> None:
        self._loop_enabled = enabled


autonomous_brain = AutonomousBrain()
