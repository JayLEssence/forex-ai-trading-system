from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from forex_ai_system.validation.readiness_scorer import (
    ReadinessInputs,
    ReadinessScorer,
    ReadinessThreshold,
)


class GoNoGoDecision(StrEnum):
    GO = "GO"
    HOLD = "HOLD"
    NO_GO = "NO_GO"


@dataclass
class GoNoGoResult:
    decision: GoNoGoDecision
    readiness_score: float
    reasons: list[str]
    details: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision.value,
            "readiness_score": round(self.readiness_score, 2),
            "reasons": self.reasons,
            "details": self.details,
        }


class GoNoGoEngine:
    def __init__(self, scorer: ReadinessScorer | None = None):
        self._scorer = scorer or ReadinessScorer()

    def evaluate(
        self,
        readiness_score: float | None = None,
        inputs: ReadinessInputs | None = None,
        last_7d_win_rate: float = 0.0,
        last_7d_return_pct: float = 0.0,
        max_drawdown_pct: float = 0.0,
        system_health: float = 100.0,
        execution_reliability: float = 100.0,
        consecutive_losses: int = 0,
        risk_of_ruin_pct: float = 0.0,
    ) -> GoNoGoResult:
        reasons: list[str] = []

        if readiness_score is None and inputs is not None:
            result = self._scorer.compute(inputs)
            readiness_score = result["readiness_score"]
        elif readiness_score is None:
            readiness_score = 100.0

        threshold = self._classify(readiness_score)

        details = {
            "readiness_score": readiness_score,
            "threshold": threshold.value,
            "last_7d_win_rate": last_7d_win_rate,
            "last_7d_return_pct": last_7d_return_pct,
            "max_drawdown_pct": max_drawdown_pct,
            "system_health": system_health,
            "execution_reliability": execution_reliability,
            "consecutive_losses": consecutive_losses,
            "risk_of_ruin_pct": risk_of_ruin_pct,
        }

        # GO decision
        if readiness_score >= 85 and max_drawdown_pct < 15 and execution_reliability >= 95:
            reasons.append("Readiness score >= 85")
            reasons.append(f"Max drawdown {max_drawdown_pct:.1f}% < 15%")
            reasons.append(f"Execution reliability {execution_reliability:.1f}% >= 95%")
            return GoNoGoResult(
                decision=GoNoGoDecision.GO,
                readiness_score=readiness_score,
                reasons=reasons,
                details=details,
            )

        # HOLD decision
        hold_reasons: list[str] = []
        if readiness_score < 50:
            hold_reasons.append(f"Readiness score {readiness_score:.1f} below 50")
        if max_drawdown_pct > 20:
            hold_reasons.append(f"Max drawdown {max_drawdown_pct:.1f}% exceeds 20%")
        if execution_reliability < 80:
            hold_reasons.append(f"Execution reliability {execution_reliability:.1f}% below 80%")
        if system_health < 60:
            hold_reasons.append(f"System health {system_health:.1f} below 60")
        if risk_of_ruin_pct > 25:
            hold_reasons.append(f"Risk of ruin {risk_of_ruin_pct:.1f}% > 25%")
        if consecutive_losses >= 7:
            hold_reasons.append(f"{consecutive_losses} consecutive losses")

        if hold_reasons:
            reasons.extend(hold_reasons)
            if readiness_score < 60 or risk_of_ruin_pct > 30 or max_drawdown_pct > 25:
                return GoNoGoResult(
                    decision=GoNoGoDecision.NO_GO,
                    readiness_score=readiness_score,
                    reasons=reasons,
                    details=details,
                )
            return GoNoGoResult(
                decision=GoNoGoDecision.HOLD,
                readiness_score=readiness_score,
                reasons=reasons,
                details=details,
            )

        return GoNoGoResult(
            decision=GoNoGoDecision.HOLD,
            readiness_score=readiness_score,
            reasons=["No strong GO signal, but no critical failures. Proceed with caution."],
            details=details,
        )

    def _classify(self, score: float) -> ReadinessThreshold:
        if score >= 95:
            return ReadinessThreshold.ADVANCED
        if score >= 85:
            return ReadinessThreshold.STRONG_CANDIDATE
        if score >= 70:
            return ReadinessThreshold.PAPER_READY
        if score >= 50:
            return ReadinessThreshold.UNSTABLE
        return ReadinessThreshold.NOT_READY


_go_no_go: GoNoGoEngine | None = None


def get_go_no_go() -> GoNoGoEngine:
    global _go_no_go
    if _go_no_go is None:
        _go_no_go = GoNoGoEngine()
    return _go_no_go
