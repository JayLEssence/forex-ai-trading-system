from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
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


class Strategy(Enum):
    AI_SIGNAL_ENGINE = "ai_signal_engine"
    SMA_CROSSOVER = "sma_crossover"
    RSI_STRATEGY = "rsi_only"
    BOLLINGER_MEAN_REVERSION = "bollinger_reversion"
    RANDOM_BASELINE = "random"

    @classmethod
    def from_value(cls, v: str) -> Strategy:
        for s in cls:
            if s.value == v:
                return s
        return cls.SMA_CROSSOVER


ALL_STRATEGIES = [s.value for s in Strategy]
TRADING_STRATEGIES = [s.value for s in Strategy if s != Strategy.RANDOM_BASELINE]

REGRESSION_KEY = "regime"
SESSION_KEY = "session"
EDGE_KEY = "edge"


@dataclass
class StrategyResult:
    strategy: str
    win: bool = False
    profit_loss: float = 0.0
    market_regime: str = ""
    trading_session: str = ""
    edge_score: int = 0
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class StrategyDecision:
    symbol: str
    selected_strategy: str
    confidence: float
    edge_score: int
    market_session: str
    market_regime: str
    reason: str
    fallback_used: bool
    rejected_strategies: list[dict[str, Any]] = field(default_factory=list)
    attribution_reference: str = ""


BASE_REGIME_WEIGHTS: dict[str, dict[str, float]] = {
    MARKET_REGIME_TRENDING: {
        Strategy.AI_SIGNAL_ENGINE.value: 0.40,
        Strategy.SMA_CROSSOVER.value: 0.30,
        Strategy.RSI_STRATEGY.value: 0.12,
        Strategy.BOLLINGER_MEAN_REVERSION.value: 0.13,
        Strategy.RANDOM_BASELINE.value: 0.05,
    },
    MARKET_REGIME_RANGING: {
        Strategy.AI_SIGNAL_ENGINE.value: 0.20,
        Strategy.SMA_CROSSOVER.value: 0.12,
        Strategy.RSI_STRATEGY.value: 0.33,
        Strategy.BOLLINGER_MEAN_REVERSION.value: 0.30,
        Strategy.RANDOM_BASELINE.value: 0.05,
    },
    MARKET_REGIME_HIGH_VOL: {
        Strategy.AI_SIGNAL_ENGINE.value: 0.25,
        Strategy.SMA_CROSSOVER.value: 0.12,
        Strategy.RSI_STRATEGY.value: 0.13,
        Strategy.BOLLINGER_MEAN_REVERSION.value: 0.45,
        Strategy.RANDOM_BASELINE.value: 0.05,
    },
    MARKET_REGIME_LOW_VOL: {
        Strategy.AI_SIGNAL_ENGINE.value: 0.35,
        Strategy.SMA_CROSSOVER.value: 0.25,
        Strategy.RSI_STRATEGY.value: 0.20,
        Strategy.BOLLINGER_MEAN_REVERSION.value: 0.15,
        Strategy.RANDOM_BASELINE.value: 0.05,
    },
}

BASE_SESSION_WEIGHTS: dict[str, dict[str, float]] = {
    TRADING_SESSION_ASIAN: {
        Strategy.AI_SIGNAL_ENGINE.value: 0.25,
        Strategy.SMA_CROSSOVER.value: 0.20,
        Strategy.RSI_STRATEGY.value: 0.20,
        Strategy.BOLLINGER_MEAN_REVERSION.value: 0.30,
        Strategy.RANDOM_BASELINE.value: 0.05,
    },
    TRADING_SESSION_LONDON: {
        Strategy.AI_SIGNAL_ENGINE.value: 0.35,
        Strategy.SMA_CROSSOVER.value: 0.25,
        Strategy.RSI_STRATEGY.value: 0.15,
        Strategy.BOLLINGER_MEAN_REVERSION.value: 0.20,
        Strategy.RANDOM_BASELINE.value: 0.05,
    },
    TRADING_SESSION_NEWYORK: {
        Strategy.AI_SIGNAL_ENGINE.value: 0.30,
        Strategy.SMA_CROSSOVER.value: 0.20,
        Strategy.RSI_STRATEGY.value: 0.15,
        Strategy.BOLLINGER_MEAN_REVERSION.value: 0.30,
        Strategy.RANDOM_BASELINE.value: 0.05,
    },
}

FALLBACK_STRATEGY = Strategy.SMA_CROSSOVER
SELECTION_CONFIDENCE_THRESHOLD = 0.25
MIN_ATTRIBUTION_TRADES = 5


def _classify_edge(edge_score: int) -> str:
    if edge_score >= 60:
        return "high"
    if edge_score >= 35:
        return "medium"
    return "low"


def _edge_boost_factor(edge_level: str, strategy: str) -> float:
    boost_map: dict[str, dict[str, float]] = {
        "high": {
            Strategy.AI_SIGNAL_ENGINE.value: 1.30,
            Strategy.SMA_CROSSOVER.value: 0.90,
            Strategy.RSI_STRATEGY.value: 1.00,
            Strategy.BOLLINGER_MEAN_REVERSION.value: 1.00,
            Strategy.RANDOM_BASELINE.value: 0.50,
        },
        "medium": {
            Strategy.AI_SIGNAL_ENGINE.value: 1.00,
            Strategy.SMA_CROSSOVER.value: 1.00,
            Strategy.RSI_STRATEGY.value: 1.00,
            Strategy.BOLLINGER_MEAN_REVERSION.value: 1.00,
            Strategy.RANDOM_BASELINE.value: 0.80,
        },
        "low": {
            Strategy.AI_SIGNAL_ENGINE.value: 0.60,
            Strategy.SMA_CROSSOVER.value: 1.30,
            Strategy.RSI_STRATEGY.value: 1.00,
            Strategy.BOLLINGER_MEAN_REVERSION.value: 1.00,
            Strategy.RANDOM_BASELINE.value: 0.50,
        },
    }
    return boost_map.get(edge_level, boost_map["medium"]).get(strategy, 1.0)


class MetaStrategyEngine:
    def __init__(self) -> None:
        self._regime_weights: dict[str, dict[str, float]] = {
            k: dict(v) for k, v in BASE_REGIME_WEIGHTS.items()
        }
        self._session_weights: dict[str, dict[str, float]] = {
            k: dict(v) for k, v in BASE_SESSION_WEIGHTS.items()
        }
        self._attribution_history: dict[str, dict[str, Any]] = {}
        self._selection_history: list[StrategyDecision] = []
        self._learning_enabled: bool = True

    def reset_weights(self) -> None:
        self._regime_weights = {k: dict(v) for k, v in BASE_REGIME_WEIGHTS.items()}
        self._session_weights = {k: dict(v) for k, v in BASE_SESSION_WEIGHTS.items()}

    def select_strategy(
        self,
        symbol: str,
        *,
        trading_session: str = "unknown",
        market_regime: str = "unknown",
        edge_score: int = 50,
        volatility: float | None = None,
        spread: float | None = None,
        attribution_reports: list[AttributionReport] | None = None,
    ) -> StrategyDecision:
        regime_norm = self._normalize_regime(market_regime)
        session_norm = self._normalize_session(trading_session)
        edge_level = _classify_edge(edge_score)

        if edge_score < 40:
            return self._explicit_fallback(
                symbol, regime_norm, session_norm, edge_score,
                f"Low edge score ({edge_score} < 40) triggered fallback"
            )

        regime_w = self._regime_weights.get(
            regime_norm, BASE_REGIME_WEIGHTS.get(MARKET_REGIME_RANGING, {})
        )
        session_w = self._session_weights.get(
            session_norm, BASE_SESSION_WEIGHTS.get(TRADING_SESSION_LONDON, {})
        )

        combined: dict[str, float] = {}
        for s in TRADING_STRATEGIES:
            rw = regime_w.get(s, 0.1)
            sw = session_w.get(s, 0.1)
            combined[s] = rw * sw

        volatility_multiplier = self._volatility_multiplier(volatility, spread)
        for s in TRADING_STRATEGIES:
            if s in combined:
                combined[s] *= volatility_multiplier.get(s, 1.0)

        for s in TRADING_STRATEGIES:
            if s in combined:
                combined[s] *= _edge_boost_factor(edge_level, s)

        attribution_adjustments = self._compute_attribution_adjustments(
            regime_norm, session_norm, edge_level, attribution_reports
        )
        for s in TRADING_STRATEGIES:
            if s in combined and s in attribution_adjustments:
                combined[s] *= attribution_adjustments[s]

        total_weight = sum(combined.values())
        if total_weight > 0:
            for s in combined:
                combined[s] /= total_weight
        else:
            for s in combined:
                combined[s] = 1.0 / len(combined)

        sorted_strategies = sorted(
            combined.items(), key=lambda x: x[1], reverse=True
        )
        selected = (
            sorted_strategies[0][0] if sorted_strategies else FALLBACK_STRATEGY.value
        )
        best_weight = sorted_strategies[0][1] if sorted_strategies else 0.0
        confidence = round(best_weight * 100, 1)

        fallback_used = False
        if (
            best_weight < SELECTION_CONFIDENCE_THRESHOLD
            or selected == Strategy.RANDOM_BASELINE.value
        ):
            selected = FALLBACK_STRATEGY.value
            fallback_used = True
            confidence = 40.0

        rejected = self._build_rejected_list(
            sorted_strategies, selected, regime_norm, session_norm, edge_level
        )

        reason_parts = [
            f"Regime={regime_norm}, Session={session_norm}, Edge={edge_score}"
        ]
        if volatility is not None:
            reason_parts.append(f"Volatility={volatility:.5f}")
        if attribution_reports:
            reason_parts.append(f"Attribution={len(attribution_reports)} baseline(s)")
        if fallback_used:
            reason_parts.append(
                f"Fallback to {FALLBACK_STRATEGY.value} (low confidence)"
            )
        reason_parts.append(f"Selected: {selected}")

        attribution_ref = self._build_attribution_ref(attribution_reports)

        decision = StrategyDecision(
            symbol=symbol,
            selected_strategy=selected,
            confidence=confidence,
            edge_score=edge_score,
            market_session=session_norm,
            market_regime=regime_norm,
            reason=" | ".join(reason_parts),
            fallback_used=fallback_used,
            rejected_strategies=rejected,
            attribution_reference=attribution_ref,
        )

        self._selection_history.append(decision)
        return decision

    def _explicit_fallback(
        self,
        symbol: str,
        regime: str,
        session: str,
        edge_score: int,
        reason: str,
    ) -> StrategyDecision:
        rejected = [
            {
                "strategy": s,
                "weight": 0.0,
                "reasons": "edge_score below fallback threshold",
            }
            for s in TRADING_STRATEGIES
            if s != FALLBACK_STRATEGY.value
        ]
        decision = StrategyDecision(
            symbol=symbol,
            selected_strategy=FALLBACK_STRATEGY.value,
            confidence=40.0,
            edge_score=edge_score,
            market_session=session,
            market_regime=regime,
            reason=reason,
            fallback_used=True,
            rejected_strategies=rejected,
            attribution_reference="",
        )
        self._selection_history.append(decision)
        return decision

    def record_outcome(
        self, decision: StrategyDecision, result: StrategyResult
    ) -> None:
        key = f"{result.market_regime}|{result.trading_session}|{result.strategy}"
        entry = self._attribution_history.setdefault(key, {
            "trades": 0,
            "wins": 0,
            "total_profit": 0.0,
            "strategy": result.strategy,
            "regime": result.market_regime,
            "session": result.trading_session,
        })
        entry["trades"] += 1
        if result.win:
            entry["wins"] += 1
        entry["total_profit"] += result.profit_loss

        if (
            self._learning_enabled
            and entry["trades"] >= MIN_ATTRIBUTION_TRADES
        ):
            win_rate = entry["wins"] / entry["trades"]
            regime = result.market_regime
            strategy = result.strategy
            if (
                regime in self._regime_weights
                and strategy in self._regime_weights[regime]
            ):
                adjustment = 0.5 + win_rate * 0.5
                base = BASE_REGIME_WEIGHTS.get(regime, {}).get(strategy, 0.2)
                self._regime_weights[regime][strategy] = max(
                    0.05, min(0.60, base * adjustment)
                )

    def get_performance_stats(self) -> dict[str, Any]:
        total = len(self._selection_history)
        attribution_stats = self._build_attribution_stats()
        if total == 0:
            return {
                "total_decisions": 0,
                "strategies": {},
                "fallback_rate": 0.0,
                "fallback_count": 0,
                "learning_enabled": self._learning_enabled,
                "attribution_history": attribution_stats,
            }

        strategy_counts: dict[str, int] = {}
        fallback_count = 0
        for d in self._selection_history:
            strategy_counts[d.selected_strategy] = (
                strategy_counts.get(d.selected_strategy, 0) + 1
            )
            if d.fallback_used:
                fallback_count += 1

        strategies = {}
        for s, count in sorted(strategy_counts.items()):
            strategies[s] = {
                "times_selected": count,
                "selection_rate": round(count / total * 100, 1),
            }

        attribution_stats = self._build_attribution_stats()

        return {
            "total_decisions": total,
            "fallback_count": fallback_count,
            "fallback_rate": round(fallback_count / total * 100, 1),
            "strategies": strategies,
            "learning_enabled": self._learning_enabled,
            "attribution_history": attribution_stats,
        }

    def get_selection_history(
        self, limit: int = 50
    ) -> list[dict[str, Any]]:
        history = self._selection_history[-limit:] if limit > 0 else self._selection_history
        return [
            {
                "symbol": d.symbol,
                "selected_strategy": d.selected_strategy,
                "confidence": d.confidence,
                "edge_score": d.edge_score,
                "market_session": d.market_session,
                "market_regime": d.market_regime,
                "fallback_used": d.fallback_used,
                "reason": d.reason,
            }
            for d in history
        ]

    def set_learning(self, enabled: bool) -> None:
        self._learning_enabled = enabled

    def _build_attribution_stats(self) -> dict[str, Any]:
        attribution_keys = sorted(self._attribution_history.keys())
        stats = {}
        for k in attribution_keys:
            e = self._attribution_history[k]
            wr = round(e["wins"] / e["trades"] * 100, 1) if e["trades"] > 0 else 0.0
            stats[k] = {
                "trades": e["trades"],
                "wins": e["wins"],
                "win_rate": wr,
                "total_profit": round(e["total_profit"], 2),
            }
        return stats

    def ingest_attribution_reports(
        self, reports: dict[str, AttributionReport]
    ) -> None:
        for baseline_name, report in reports.items():
            for regime_key, sc in report.by_regime.items():
                if sc.ai.total_trades >= MIN_ATTRIBUTION_TRADES:
                    strategy = (
                        Strategy.AI_SIGNAL_ENGINE.value
                        if sc.ai_better is True
                        else baseline_name
                    )
                    metrics = sc.ai if sc.ai_better is True else sc.baseline
                    self._apply_attribution_segment(
                        strategy, regime_key, None, metrics
                    )
            for session_key, sc in report.by_session.items():
                if sc.ai.total_trades >= MIN_ATTRIBUTION_TRADES:
                    strategy = (
                        Strategy.AI_SIGNAL_ENGINE.value
                        if sc.ai_better is True
                        else baseline_name
                    )
                    metrics = sc.ai if sc.ai_better is True else sc.baseline
                    self._apply_attribution_segment(
                        strategy, None, session_key, metrics
                    )

    def _apply_attribution_segment(
        self,
        strategy: str,
        regime: str | None,
        session: str | None,
        metrics: Any,
    ) -> None:
        if regime:
            key = f"{regime}|any|{strategy}"
        elif session:
            key = f"any|{session}|{strategy}"
        else:
            return
        entry = self._attribution_history.setdefault(key, {
            "trades": 0,
            "wins": 0,
            "total_profit": 0.0,
            "strategy": strategy,
            "regime": regime or "any",
            "session": session or "any",
        })
        entry["trades"] = max(entry["trades"], metrics.total_trades)
        entry["wins"] = max(entry["wins"], metrics.winning_trades)
        entry["total_profit"] = max(entry["total_profit"], metrics.net_profit)

    def _normalize_regime(self, regime: str) -> str:
        if regime in (
            MARKET_REGIME_TRENDING,
            MARKET_REGIME_RANGING,
            MARKET_REGIME_HIGH_VOL,
            MARKET_REGIME_LOW_VOL,
        ):
            return regime
        return MARKET_REGIME_RANGING

    def _normalize_session(self, session: str) -> str:
        if session in (
            TRADING_SESSION_ASIAN,
            TRADING_SESSION_LONDON,
            TRADING_SESSION_NEWYORK,
        ):
            return session
        return TRADING_SESSION_LONDON

    def _volatility_multiplier(
        self, volatility: float | None, spread: float | None
    ) -> dict[str, float]:
        vm: dict[str, float] = {s: 1.0 for s in TRADING_STRATEGIES}
        if volatility is None:
            return vm
        if volatility > 0.002:
            vm[Strategy.AI_SIGNAL_ENGINE.value] = 0.85
            vm[Strategy.SMA_CROSSOVER.value] = 0.70
            vm[Strategy.RSI_STRATEGY.value] = 0.80
            vm[Strategy.BOLLINGER_MEAN_REVERSION.value] = 1.40
        elif volatility < 0.0003:
            vm[Strategy.AI_SIGNAL_ENGINE.value] = 1.15
            vm[Strategy.SMA_CROSSOVER.value] = 1.10
            vm[Strategy.RSI_STRATEGY.value] = 0.90
            vm[Strategy.BOLLINGER_MEAN_REVERSION.value] = 0.80
        if spread is not None and spread > 0.0002:
            vm[Strategy.AI_SIGNAL_ENGINE.value] *= 0.90
            vm[Strategy.BOLLINGER_MEAN_REVERSION.value] *= 0.85
        return vm

    def _compute_attribution_adjustments(
        self,
        regime: str,
        session: str,
        edge_level: str,
        attribution_reports: list[AttributionReport] | None,
    ) -> dict[str, float]:
        adjustments: dict[str, float] = {s: 1.0 for s in TRADING_STRATEGIES}
        if not attribution_reports:
            return adjustments

        for report in attribution_reports:
            for sc in report.by_regime.values():
                if (
                    sc.segment_name == regime
                    and sc.ai.total_trades >= MIN_ATTRIBUTION_TRADES
                ):
                    adj = 1.2 if sc.ai_better is True else 0.85
                    adjustments[Strategy.AI_SIGNAL_ENGINE.value] *= adj
                    b_adj = 0.85 if sc.ai_better is True else 1.2
                    adjustments[report.baseline_name] = (
                        adjustments.get(report.baseline_name, 1.0) * b_adj
                    )
            for sc in report.by_session.values():
                if (
                    sc.segment_name == session
                    and sc.ai.total_trades >= MIN_ATTRIBUTION_TRADES
                ):
                    adj = 1.2 if sc.ai_better is True else 0.85
                    adjustments[Strategy.AI_SIGNAL_ENGINE.value] *= adj
                    b_adj = 0.85 if sc.ai_better is True else 1.2
                    adjustments[report.baseline_name] = (
                        adjustments.get(report.baseline_name, 1.0) * b_adj
                    )
            for sc in report.by_edge_bucket.values():
                if (
                    sc.ai.total_trades >= MIN_ATTRIBUTION_TRADES
                    and sc.ai_better is True
                    and _edge_bucket_from_label(sc.segment_name) == edge_level
                ):
                    adjustments[Strategy.AI_SIGNAL_ENGINE.value] *= 1.25

        return adjustments

    def _build_rejected_list(
        self,
        sorted_strategies: list[tuple[str, float]],
        selected: str,
        regime: str,
        session: str,
        edge_level: str,
    ) -> list[dict[str, Any]]:
        rejected: list[dict[str, Any]] = []
        for s, w in sorted_strategies:
            if s == selected:
                continue
            reasons = []
            if w < SELECTION_CONFIDENCE_THRESHOLD:
                reasons.append(f"low weight ({w:.3f})")
            if regime in self._regime_weights and s in self._regime_weights[regime]:
                rw = self._regime_weights[regime][s]
                reasons.append(f"regime weight={rw:.2f}")
            if edge_level == "low" and s == Strategy.AI_SIGNAL_ENGINE.value:
                reasons.append("edge_boost_penalty=0.60")
            rejected.append({
                "strategy": s,
                "weight": round(w, 4),
                "reasons": "; ".join(reasons) if reasons else "inferior composite score",
            })
        return rejected

    def _build_attribution_ref(
        self, attribution_reports: list[AttributionReport] | None
    ) -> str:
        if not attribution_reports:
            return ""
        win_segments = []
        for report in attribution_reports:
            for sc in report.by_regime.values():
                if (
                    sc.ai_better is True
                    and sc.ai.total_trades >= MIN_ATTRIBUTION_TRADES
                ):
                    win_segments.append(
                        f"{report.baseline_name}/regime:{sc.segment_name}"
                    )
        return "; ".join(win_segments[:5]) if win_segments else "no strong attribution signal"


def _edge_bucket_from_label(label: str) -> str:
    if label in ("86-100", "71-85"):
        return "high"
    if label in ("51-70",):
        return "medium"
    return "low"


meta_strategy_engine = MetaStrategyEngine()
