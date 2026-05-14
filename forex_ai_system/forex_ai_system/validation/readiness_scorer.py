from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from forex_ai_system.capital_management import RiskOfRuinModel


class ReadinessThreshold(StrEnum):
    NOT_READY = "not_ready"
    UNSTABLE = "unstable"
    PAPER_READY = "paper_ready"
    STRONG_CANDIDATE = "strong_candidate"
    ADVANCED = "advanced"


THRESHOLD_BOUNDS: dict[ReadinessThreshold, tuple[float, float]] = {
    ReadinessThreshold.NOT_READY: (0, 49),
    ReadinessThreshold.UNSTABLE: (50, 69),
    ReadinessThreshold.PAPER_READY: (70, 84),
    ReadinessThreshold.STRONG_CANDIDATE: (85, 94),
    ReadinessThreshold.ADVANCED: (95, 100),
}


def classify_readiness(score: float) -> ReadinessThreshold:
    for threshold, (lo, hi) in THRESHOLD_BOUNDS.items():
        if lo <= score <= hi:
            return threshold
    return ReadinessThreshold.NOT_READY


@dataclass
class ReadinessInputs:
    signal_consistency: float = 0.0
    paper_trading_profitability: float = 0.0
    max_drawdown_pct: float = 0.0
    failover_success_rate: float = 100.0
    risk_of_ruin_pct: float = 0.0
    execution_avg_latency_ms: float = 0.0
    attribution_consistency: float = 0.0
    strategy_selection_stability: float = 0.0


class ReadinessScorer:
    def __init__(self):
        self._ruin_model = RiskOfRuinModel()

    def compute(self, inputs: ReadinessInputs) -> dict[str, Any]:
        penalties: list[str] = []
        score = 100.0

        sig = inputs.signal_consistency
        if sig < 0.4:
            score -= 15
            penalties.append("signal_consistency_below_40pct")
        elif sig < 0.6:
            score -= 8
            penalties.append("signal_consistency_below_60pct")
        elif sig < 0.75:
            score -= 3

        prof = inputs.paper_trading_profitability
        if prof < -10:
            score -= 20
            penalties.append("profitability_below_minus_10pct")
        elif prof < -5:
            score -= 10
            penalties.append("profitability_below_minus_5pct")
        elif prof < 0:
            score -= 5
            penalties.append("negative_profitability")

        dd = inputs.max_drawdown_pct
        if dd > 25:
            score -= 20
            penalties.append("max_drawdown_exceeds_25pct")
        elif dd > 15:
            score -= 10
            penalties.append("max_drawdown_exceeds_15pct")
        elif dd > 10:
            score -= 5

        failover = inputs.failover_success_rate
        if failover < 50:
            score -= 15
            penalties.append("failover_rate_below_50pct")
        elif failover < 80:
            score -= 8
            penalties.append("failover_rate_below_80pct")

        ruin = inputs.risk_of_ruin_pct
        if ruin > 30:
            score -= 20
            penalties.append("risk_of_ruin_above_30pct")
        elif ruin > 15:
            score -= 10
            penalties.append("risk_of_ruin_above_15pct")

        lat = inputs.execution_avg_latency_ms
        if lat > 500:
            score -= 10
            penalties.append("avg_latency_above_500ms")
        elif lat > 200:
            score -= 5
            penalties.append("avg_latency_above_200ms")

        attr = inputs.attribution_consistency
        if attr < 0.5:
            score -= 10
            penalties.append("attribution_consistency_below_50pct")
        elif attr < 0.7:
            score -= 5

        strat = inputs.strategy_selection_stability
        if strat < 0.5:
            score -= 10
            penalties.append("strategy_stability_below_50pct")
        elif strat < 0.7:
            score -= 5

        final = max(0.0, min(100.0, score))
        threshold = classify_readiness(final)

        return {
            "readiness_score": round(final, 2),
            "threshold": threshold.value,
            "threshold_label": threshold.name.replace("_", " ").title(),
            "penalties": penalties,
            "breakdown": {
                "signal_consistency": inputs.signal_consistency,
                "paper_trading_profitability": inputs.paper_trading_profitability,
                "max_drawdown_pct": inputs.max_drawdown_pct,
                "failover_success_rate": inputs.failover_success_rate,
                "risk_of_ruin_pct": inputs.risk_of_ruin_pct,
                "execution_avg_latency_ms": inputs.execution_avg_latency_ms,
                "attribution_consistency": inputs.attribution_consistency,
                "strategy_selection_stability": inputs.strategy_selection_stability,
            },
        }

    def compute_from_session(
        self,
        total_trades: int,
        win_rate: float,
        total_return_pct: float,
        max_drawdown_pct: float,
        failover_rate: float = 100.0,
        avg_latency_ms: float = 0.0,
        attribution: float = 1.0,
        strategy_stability: float = 1.0,
    ) -> dict[str, Any]:
        ruin_pct = self._ruin_model.compute_ruin(10000).probability_pct

        inputs = ReadinessInputs(
            signal_consistency=win_rate / 100.0,
            paper_trading_profitability=total_return_pct,
            max_drawdown_pct=max_drawdown_pct,
            failover_success_rate=failover_rate,
            risk_of_ruin_pct=ruin_pct,
            execution_avg_latency_ms=avg_latency_ms,
            attribution_consistency=attribution,
            strategy_selection_stability=strategy_stability,
        )
        return self.compute(inputs)


_readiness_scorer: ReadinessScorer | None = None


def get_readiness_scorer() -> ReadinessScorer:
    global _readiness_scorer
    if _readiness_scorer is None:
        _readiness_scorer = ReadinessScorer()
    return _readiness_scorer
