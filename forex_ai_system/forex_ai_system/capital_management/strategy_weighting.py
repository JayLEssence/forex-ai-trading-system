from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


STRATEGY_NAMES = [
    "AI_SIGNAL_ENGINE",
    "SMA_CROSSOVER",
    "RSI_STRATEGY",
    "BOLLINGER_REVERSION",
]


@dataclass
class StrategyWeight:
    name: str
    weight: float
    performance_score: float
    sharpe_ratio: float
    drawdown_contribution: float
    edge_score: float
    regime_compatibility: float
    is_active: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "weight": round(self.weight, 4),
            "performance_score": round(self.performance_score, 4),
            "sharpe_ratio": round(self.sharpe_ratio, 4),
            "drawdown_contribution": round(self.drawdown_contribution, 4),
            "edge_score": round(self.edge_score, 4),
            "regime_compatibility": round(self.regime_compatibility, 4),
            "is_active": self.is_active,
        }


@dataclass
class WeightingDecision:
    weights: list[StrategyWeight]
    timestamp: float
    rebalancing_needed: bool
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "weights": [w.to_dict() for w in self.weights],
            "timestamp": self.timestamp,
            "rebalancing_needed": self.rebalancing_needed,
            "reason": self.reason,
        }


class StrategyCapitalWeighting:
    def __init__(self):
        self._strategy_data: dict[str, dict[str, Any]] = {
            name: {
                "trades": [],
                "pnl": [],
                "sharpe": 0.0,
                "drawdown": 0.0,
                "edge": 50.0,
                "active": True,
                "weight": 1.0 / len(STRATEGY_NAMES),
            }
            for name in STRATEGY_NAMES
        }
        self._last_rebalance: float = 0.0
        self._rebalance_interval: float = 86400.0

    def record_trade(
        self, strategy: str, profit_pct: float, edge_score: float | None = None,
    ) -> None:
        if strategy not in self._strategy_data:
            logger.warning("Unknown strategy: %s", strategy)
            return
        data = self._strategy_data[strategy]
        data["trades"].append(time.time())
        data["pnl"].append(profit_pct)
        if len(data["trades"]) > 200:
            data["trades"] = data["trades"][-200:]
            data["pnl"] = data["pnl"][-200:]
        if edge_score is not None:
            data["edge"] = 0.7 * data["edge"] + 0.3 * edge_score
        self._update_metrics(strategy)

    def _update_metrics(self, strategy: str) -> None:
        data = self._strategy_data[strategy]
        pnl = data["pnl"]
        if len(pnl) < 5:
            return
        mean = sum(pnl) / len(pnl)
        variance = sum((p - mean) ** 2 for p in pnl) / len(pnl)
        std = variance ** 0.5
        data["sharpe"] = mean / std if std > 0 else 0.0
        cumulative = 0.0
        peak = 0.0
        max_dd = 0.0
        for p in pnl:
            cumulative += p
            if cumulative > peak:
                peak = cumulative
            dd = peak - cumulative
            if dd > max_dd:
                max_dd = dd
        data["drawdown"] = max_dd

    def compute_weights(self, regime: str | None = None) -> WeightingDecision:
        scores: dict[str, float] = {}
        for name in STRATEGY_NAMES:
            data = self._strategy_data[name]
            if not data["active"] or len(data["pnl"]) < 5:
                scores[name] = 0.0
                continue

            perf_score = data["sharpe"] if data["sharpe"] > 0 else 0.0
            dd_penalty = min(1.0, data["drawdown"] / 10.0) if data["drawdown"] > 0 else 0.0
            edge_bonus = data["edge"] / 100.0
            regime_mult = self._regime_compatibility(name, regime or "UNKNOWN")

            score = perf_score * 0.35 + edge_bonus * 0.25 + regime_mult * 0.25 - dd_penalty * 0.15
            scores[name] = max(0.0, score)

        total_score = sum(scores.values())
        if total_score <= 0:
            equal = 1.0 / len(STRATEGY_NAMES)
            weights = {name: equal for name in STRATEGY_NAMES}
        else:
            weights = {name: s / total_score for name, s in scores.items()}

        now = time.time()
        needs_rebalance = (now - self._last_rebalance) >= self._rebalance_interval

        for name in STRATEGY_NAMES:
            self._strategy_data[name]["weight"] = weights[name]

        strategy_weights = [
            StrategyWeight(
                name=name,
                weight=weights[name],
                performance_score=self._strategy_data[name]["sharpe"],
                sharpe_ratio=self._strategy_data[name]["sharpe"],
                drawdown_contribution=self._strategy_data[name]["drawdown"],
                edge_score=self._strategy_data[name]["edge"],
                regime_compatibility=self._regime_compatibility(name, regime or "UNKNOWN"),
                is_active=self._strategy_data[name]["active"],
            )
            for name in STRATEGY_NAMES
        ]

        if needs_rebalance:
            self._last_rebalance = now

        return WeightingDecision(
            weights=strategy_weights,
            timestamp=now,
            rebalancing_needed=needs_rebalance,
            reason="Periodic rebalance" if needs_rebalance else "On-demand computation",
        )

    def _regime_compatibility(self, strategy: str, regime: str) -> float:
        compatibility: dict[str, dict[str, float]] = {
            "AI_SIGNAL_ENGINE": {
                "TRENDING": 0.9, "RANGING": 0.6,
                "HIGH_VOLATILITY": 0.4, "LOW_VOLATILITY": 0.8, "UNKNOWN": 0.5,
            },
            "SMA_CROSSOVER": {
                "TRENDING": 0.8, "RANGING": 0.3,
                "HIGH_VOLATILITY": 0.3, "LOW_VOLATILITY": 0.7, "UNKNOWN": 0.5,
            },
            "RSI_STRATEGY": {
                "TRENDING": 0.3, "RANGING": 0.8,
                "HIGH_VOLATILITY": 0.5, "LOW_VOLATILITY": 0.6, "UNKNOWN": 0.5,
            },
            "BOLLINGER_REVERSION": {
                "TRENDING": 0.2, "RANGING": 0.9,
                "HIGH_VOLATILITY": 0.6, "LOW_VOLATILITY": 0.7, "UNKNOWN": 0.5,
            },
        }
        return compatibility.get(strategy, {}).get(regime, 0.5)

    def set_active(self, strategy: str, active: bool) -> None:
        if strategy in self._strategy_data:
            self._strategy_data[strategy]["active"] = active

    def get_strategy_risk_contribution(self) -> dict[str, float]:
        contributions: dict[str, float] = {}
        for name in STRATEGY_NAMES:
            data = self._strategy_data[name]
            contributions[name] = data["drawdown"] * data.get("weight", 0)
        return contributions

    def get_summary(self) -> dict[str, Any]:
        return {
            name: {
                "weight": round(data["weight"], 4),
                "sharpe": round(data["sharpe"], 4),
                "drawdown": round(data["drawdown"], 4),
                "edge": round(data["edge"], 2),
                "active": data["active"],
                "trade_count": len(data["pnl"]),
            }
            for name, data in self._strategy_data.items()
        }

    def reset(self) -> None:
        for name in self._strategy_data:
            self._strategy_data[name] = {
                "trades": [], "pnl": [], "sharpe": 0.0, "drawdown": 0.0,
                "edge": 50.0, "active": True, "weight": 1.0 / len(STRATEGY_NAMES),
            }
        logger.info("StrategyCapitalWeighting reset")
