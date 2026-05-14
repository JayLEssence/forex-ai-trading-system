from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from forex_ai_system.analytics.attribution_report import (
    MARKET_REGIME_HIGH_VOL,
    MARKET_REGIME_LOW_VOL,
    MARKET_REGIME_RANGING,
    MARKET_REGIME_TRENDING,
    TRADING_SESSION_ASIAN,
    TRADING_SESSION_LONDON,
    TRADING_SESSION_NEWYORK,
    AttributionReport,
)
from forex_ai_system.analytics.meta_strategy_engine import Strategy

OPTIMIZER_STRATEGIES = [
    Strategy.AI_SIGNAL_ENGINE.value,
    Strategy.SMA_CROSSOVER.value,
    Strategy.RSI_STRATEGY.value,
    Strategy.BOLLINGER_MEAN_REVERSION.value,
]

OPTIMIZER_SESSIONS = [
    TRADING_SESSION_ASIAN,
    TRADING_SESSION_LONDON,
    TRADING_SESSION_NEWYORK,
]

OPTIMIZER_REGIMES = [
    MARKET_REGIME_TRENDING,
    MARKET_REGIME_RANGING,
    MARKET_REGIME_HIGH_VOL,
    MARKET_REGIME_LOW_VOL,
]

INITIAL_GLOBAL_WEIGHTS: dict[str, float] = {
    Strategy.AI_SIGNAL_ENGINE.value: 0.40,
    Strategy.SMA_CROSSOVER.value: 0.20,
    Strategy.RSI_STRATEGY.value: 0.20,
    Strategy.BOLLINGER_MEAN_REVERSION.value: 0.20,
}

MIN_WEIGHT = 0.05
MAX_WEIGHT = 0.70
EMA_ALPHA = 0.30
STABILITY_WINDOW = 20
WEIGHT_DECAY_FACTOR = 0.95


@dataclass
class TradeOutcome:
    strategy: str
    symbol: str
    win: bool
    profit_loss: float
    market_regime: str
    trading_session: str
    edge_score: int
    sharpe_contribution: float = 0.0
    drawdown_pct: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)

    @classmethod
    def from_meta_result(
        cls, strategy: str, symbol: str, win: bool, profit_loss: float,
        regime: str, session: str, edge: int = 50,
    ) -> TradeOutcome:
        return cls(
            strategy=strategy,
            symbol=symbol,
            win=win,
            profit_loss=profit_loss,
            market_regime=regime,
            trading_session=session,
            edge_score=edge,
        )


@dataclass
class StrategyWeightsUpdate:
    timestamp: datetime
    symbol: str
    global_weights: dict[str, float]
    regime_weights: dict[str, dict[str, float]]
    session_weights: dict[str, dict[str, float]]
    recent_performance_summary: dict[str, Any]
    weight_changes: dict[str, float]
    reason: str


@dataclass
class _PerformanceSnapshot:
    trades: int = 0
    wins: int = 0
    total_profit: float = 0.0
    total_loss: float = 0.0
    sharpe_sum: float = 0.0
    drawdown_sum: float = 0.0
    edge_sum: int = 0

    @property
    def win_rate(self) -> float:
        return self.wins / self.trades if self.trades > 0 else 0.0

    @property
    def profit_factor(self) -> float:
        if self.total_loss > 0:
            return self.total_profit / self.total_loss
        if self.total_profit > 0:
            return float("inf")
        return 0.0

    @property
    def avg_profit(self) -> float:
        return self.total_profit / self.trades if self.trades > 0 else 0.0

    @property
    def avg_edge(self) -> float:
        return self.edge_sum / self.trades if self.trades > 0 else 0.0


class LiveStrategyOptimizer:
    def __init__(self) -> None:
        self._global_weights: dict[str, float] = dict(INITIAL_GLOBAL_WEIGHTS)
        self._smoothed_global: dict[str, float] = dict(INITIAL_GLOBAL_WEIGHTS)

        self._regime_weights: dict[str, dict[str, float]] = {}
        for r in OPTIMIZER_REGIMES:
            self._regime_weights[r] = dict(INITIAL_GLOBAL_WEIGHTS)

        self._session_weights: dict[str, dict[str, float]] = {}
        for s in OPTIMIZER_SESSIONS:
            self._session_weights[s] = dict(INITIAL_GLOBAL_WEIGHTS)

        self._performance: dict[str, _PerformanceSnapshot] = {}
        self._outcome_history: list[TradeOutcome] = []
        self._weight_history: list[dict[str, Any]] = []
        self._update_count: int = 0

    def record_outcome(self, outcome: TradeOutcome) -> None:
        self._outcome_history.append(outcome)

        for bucket_key in self._bucket_keys(outcome):
            snap = self._performance.setdefault(bucket_key, _PerformanceSnapshot())
            snap.trades += 1
            if outcome.win:
                snap.wins += 1
                snap.total_profit += outcome.profit_loss
            else:
                snap.total_loss += abs(outcome.profit_loss)
            snap.sharpe_sum += outcome.sharpe_contribution
            snap.drawdown_sum += outcome.drawdown_pct
            snap.edge_sum += outcome.edge_score

    def record_outcomes_batch(self, outcomes: list[TradeOutcome]) -> None:
        for o in outcomes:
            self.record_outcome(o)

    def _bucket_keys(self, outcome: TradeOutcome) -> list[str]:
        return [
            f"global|{outcome.strategy}",
            f"regime:{outcome.market_regime}|{outcome.strategy}",
            f"session:{outcome.trading_session}|{outcome.strategy}",
        ]

    def update_weights(self, symbol: str = "EURUSD") -> StrategyWeightsUpdate:
        self._update_count += 1

        old_global = dict(self._global_weights)

        for strategy in OPTIMIZER_STRATEGIES:
            global_key = f"global|{strategy}"
            perf = self._performance.get(global_key)
            if perf is not None and perf.trades > 0:
                target = self._compute_target_weight(perf)
                self._smoothed_global[strategy] = self._ema(
                    self._smoothed_global[strategy], target, perf.trades
                )

        self._global_weights = dict(self._smoothed_global)
        self._enforce_bounds(self._global_weights)

        for regime in OPTIMIZER_REGIMES:
            for strategy in OPTIMIZER_STRATEGIES:
                key = f"regime:{regime}|{strategy}"
                perf = self._performance.get(key)
                if perf is not None and perf.trades > 0:
                    target = self._compute_target_weight(perf)
                    self._regime_weights[regime][strategy] = self._ema(
                        self._regime_weights[regime][strategy], target, perf.trades
                    )
            self._enforce_bounds(self._regime_weights[regime])

        for session in OPTIMIZER_SESSIONS:
            for strategy in OPTIMIZER_STRATEGIES:
                key = f"session:{session}|{strategy}"
                perf = self._performance.get(key)
                if perf is not None and perf.trades > 0:
                    target = self._compute_target_weight(perf)
                    self._session_weights[session][strategy] = self._ema(
                        self._session_weights[session][strategy], target, perf.trades
                    )
            self._enforce_bounds(self._session_weights[session])

        weight_changes: dict[str, float] = {}
        for s in OPTIMIZER_STRATEGIES:
            diff = round(self._global_weights[s] - old_global.get(s, INITIAL_GLOBAL_WEIGHTS[s]), 4)
            if abs(diff) >= 0.001:
                weight_changes[s] = diff

        summary = self._build_performance_summary()
        reason = self._build_reason(weight_changes, summary)

        self._weight_history.append({
            "timestamp": datetime.now(),
            "global_weights": dict(self._global_weights),
            "regime_weights": {r: dict(w) for r, w in self._regime_weights.items()},
            "session_weights": {s: dict(w) for s, w in self._session_weights.items()},
            "reason": reason,
        })

        return StrategyWeightsUpdate(
            timestamp=datetime.now(),
            symbol=symbol,
            global_weights=dict(self._global_weights),
            regime_weights={r: dict(w) for r, w in self._regime_weights.items()},
            session_weights={s: dict(w) for s, w in self._session_weights.items()},
            recent_performance_summary=summary,
            weight_changes=weight_changes,
            reason=reason,
        )

    def _compute_target_weight(self, perf: _PerformanceSnapshot) -> float:
        wr_score = perf.win_rate * 0.30
        pf = perf.profit_factor
        if pf == float("inf") or pf > 10:
            pf_normalized = 0.5
        else:
            pf_normalized = pf / (pf + 2) * 0.5
        profit_score = min(abs(perf.avg_profit) / 200, 0.20) if perf.avg_profit > 0 else -0.10
        edge_corr = (perf.avg_edge / 100) * 0.10 if perf.avg_edge > 0 else 0.0
        avg_dd = perf.drawdown_sum / perf.trades if perf.trades > 0 else 0.0
        dd_penalty = min(avg_dd / 10, 0.20)
        return max(0.0, min(1.0, wr_score + pf_normalized + profit_score + edge_corr - dd_penalty))

    def _ema(self, old: float, target: float, trade_count: int) -> float:
        effective_alpha = self._compute_effective_alpha(trade_count)
        return old * (1 - effective_alpha) + target * effective_alpha

    def _compute_effective_alpha(self, trade_count: int) -> float:
        if trade_count < STABILITY_WINDOW:
            scale = trade_count / STABILITY_WINDOW
            return EMA_ALPHA * scale
        return EMA_ALPHA

    def _enforce_bounds(self, weights: dict[str, float]) -> None:
        for s in OPTIMIZER_STRATEGIES:
            weights[s] = max(MIN_WEIGHT, min(MAX_WEIGHT, weights[s]))
        total = sum(weights.values())
        if total > 0:
            for s in OPTIMIZER_STRATEGIES:
                weights[s] /= total
        # re-clamp after normalization in case of precision issues
        for s in OPTIMIZER_STRATEGIES:
            weights[s] = round(max(MIN_WEIGHT, min(MAX_WEIGHT, weights[s])), 4)

    def _build_performance_summary(self) -> dict[str, Any]:
        strategies: dict[str, dict[str, Any]] = {}
        for strategy in OPTIMIZER_STRATEGIES:
            key = f"global|{strategy}"
            perf = self._performance.get(key)
            if perf is not None and perf.trades > 0:
                strategies[strategy] = {
                    "trades": perf.trades,
                    "wins": perf.wins,
                    "win_rate": round(perf.win_rate, 4),
                    "profit_factor": (
                        round(perf.profit_factor, 4)
                        if perf.profit_factor != float("inf") else None
                    ),
                    "total_profit": round(perf.total_profit, 2),
                    "avg_profit": round(perf.avg_profit, 2),
                }
            else:
                strategies[strategy] = {"trades": 0}
        regime_data = {}
        for r in OPTIMIZER_REGIMES:
            rdata = {}
            for s in OPTIMIZER_STRATEGIES:
                key = f"regime:{r}|{s}"
                perf = self._performance.get(key)
                if perf is not None and perf.trades > 0:
                    rdata[s] = {
                        "trades": perf.trades,
                        "win_rate": round(perf.win_rate, 4),
                        "total_profit": round(perf.total_profit, 2),
                    }
            if rdata:
                regime_data[r] = rdata
        return {
            "total_outcomes": len(self._outcome_history),
            "strategies": strategies,
            "regime_data": regime_data,
            "update_count": self._update_count,
            "stability_trades_required": STABILITY_WINDOW,
        }

    def _build_reason(self, changes: dict[str, float], summary: dict[str, Any]) -> str:
        parts = [f"Update #{self._update_count}"]
        total = summary.get("total_outcomes", 0)
        parts.append(f"Total outcomes: {total}")
        if changes:
            change_strs = [
                f"{s}: {'+' if v > 0 else ''}{v:.4f}"
                for s, v in sorted(changes.items())
            ]
            parts.append(f"Changes: {', '.join(change_strs)}")
        else:
            parts.append("No significant weight changes")
        return " | ".join(parts)

    def get_weights(self) -> dict[str, Any]:
        return {
            "global": dict(self._global_weights),
            "regime": {r: dict(w) for r, w in self._regime_weights.items()},
            "session": {s: dict(w) for s, w in self._session_weights.items()},
            "active_alpha": EMA_ALPHA,
            "stability_window": STABILITY_WINDOW,
            "min_weight": MIN_WEIGHT,
            "max_weight": MAX_WEIGHT,
        }

    def get_performance(self) -> dict[str, Any]:
        return self._build_performance_summary()

    def get_weight_history(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._weight_history[-limit:] if limit > 0 else self._weight_history

    def ingest_attribution_report(self, report: AttributionReport) -> None:
        for sc in report.by_regime.values():
            if sc.ai.total_trades >= 5:
                profit = sc.ai.net_profit
                for s in OPTIMIZER_STRATEGIES:
                    key = f"regime:{sc.segment_name}|{s}"
                    if s == Strategy.AI_SIGNAL_ENGINE.value and sc.ai_better is True:
                        snap = self._performance.setdefault(key, _PerformanceSnapshot())
                        snap.trades = max(snap.trades, sc.ai.total_trades)
                        snap.wins = max(snap.wins, sc.ai.winning_trades)
                        snap.total_profit = max(snap.total_profit, profit)
                    elif s != Strategy.AI_SIGNAL_ENGINE.value and sc.ai_better is False:
                        snap = self._performance.setdefault(key, _PerformanceSnapshot())
                        snap.trades = max(snap.trades, sc.baseline.total_trades)
                        snap.wins = max(snap.wins, sc.baseline.winning_trades)
                        snap.total_profit = max(snap.total_profit, sc.baseline.net_profit)

    def reset_weights(self) -> None:
        self._global_weights = dict(INITIAL_GLOBAL_WEIGHTS)
        self._smoothed_global = dict(INITIAL_GLOBAL_WEIGHTS)
        for r in OPTIMIZER_REGIMES:
            self._regime_weights[r] = dict(INITIAL_GLOBAL_WEIGHTS)
        for s in OPTIMIZER_SESSIONS:
            self._session_weights[s] = dict(INITIAL_GLOBAL_WEIGHTS)
        self._performance.clear()
        self._outcome_history.clear()
        self._weight_history.clear()
        self._update_count = 0

    def sync_to_meta_engine(self, meta_engine: Any) -> None:
        if not hasattr(meta_engine, "_regime_weights"):
            return
        for regime in OPTIMIZER_REGIMES:
            if regime in meta_engine._regime_weights:
                for strategy in OPTIMIZER_STRATEGIES:
                    if strategy in self._regime_weights[regime]:
                        meta_engine._regime_weights[regime][strategy] = (
                            self._regime_weights[regime][strategy]
                        )
        for session in OPTIMIZER_SESSIONS:
            if session in meta_engine._session_weights:
                for strategy in OPTIMIZER_STRATEGIES:
                    if strategy in self._session_weights[session]:
                        meta_engine._session_weights[session][strategy] = (
                            self._session_weights[session][strategy]
                        )


live_strategy_optimizer = LiveStrategyOptimizer()
