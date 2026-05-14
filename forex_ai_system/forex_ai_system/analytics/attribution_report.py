from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from forex_ai_system.backtesting.engine import (
    MARKET_REGIME_HIGH_VOL,
    MARKET_REGIME_LOW_VOL,
    MARKET_REGIME_RANGING,
    MARKET_REGIME_TRENDING,
    TRADING_SESSION_ASIAN,
    TRADING_SESSION_LONDON,
    TRADING_SESSION_NEWYORK,
    BacktestResult,
    BacktestTrade,
)

EDGE_BUCKETS = ["0-30", "31-50", "51-70", "71-85", "86-100"]
SESSION_KEYS = [TRADING_SESSION_ASIAN, TRADING_SESSION_LONDON, TRADING_SESSION_NEWYORK]
REGIME_KEYS = [
    MARKET_REGIME_TRENDING,
    MARKET_REGIME_RANGING,
    MARKET_REGIME_HIGH_VOL,
    MARKET_REGIME_LOW_VOL,
]


def _edge_bucket(confidence: float | None) -> str:
    if confidence is None:
        return "0-30"
    pct = int(confidence * 100)
    if pct <= 30:
        return "0-30"
    if pct <= 50:
        return "31-50"
    if pct <= 70:
        return "51-70"
    if pct <= 85:
        return "71-85"
    return "86-100"


@dataclass
class SegmentMetrics:
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    net_profit: float = 0.0
    avg_profit: float = 0.0
    total_profit: float = 0.0
    total_loss: float = 0.0
    profit_factor: float = 0.0

    @classmethod
    def from_trades(cls, trades: list[BacktestTrade]) -> SegmentMetrics:
        m = cls()
        m.total_trades = len(trades)
        winning = [t for t in trades if t.profit_loss > 0]
        losing = [t for t in trades if t.profit_loss <= 0]
        m.winning_trades = len(winning)
        m.losing_trades = len(losing)
        m.win_rate = len(winning) / len(trades) if trades else 0
        m.total_profit = sum(t.profit_loss for t in winning)
        m.total_loss = abs(sum(t.profit_loss for t in losing))
        m.net_profit = sum(t.profit_loss for t in trades)
        m.avg_profit = m.net_profit / len(trades) if trades else 0
        if m.total_loss > 0:
            m.profit_factor = m.total_profit / m.total_loss
        elif m.total_profit > 0:
            m.profit_factor = float("inf")
        else:
            m.profit_factor = 0.0
        return m


@dataclass
class SegmentComparison:
    segment_name: str
    ai: SegmentMetrics = field(default_factory=SegmentMetrics)
    baseline: SegmentMetrics = field(default_factory=SegmentMetrics)
    ai_net_profit_delta: float = 0.0
    ai_win_rate_delta: float = 0.0
    ai_better: bool | None = None

    @classmethod
    def compare(
        cls, segment_name: str, ai_trades: list[BacktestTrade], baseline_trades: list[BacktestTrade]
    ) -> SegmentComparison:
        sc = cls(segment_name=segment_name)
        sc.ai = SegmentMetrics.from_trades(ai_trades)
        sc.baseline = SegmentMetrics.from_trades(baseline_trades)
        sc.ai_net_profit_delta = sc.ai.net_profit - sc.baseline.net_profit
        sc.ai_win_rate_delta = sc.ai.win_rate - sc.baseline.win_rate

        def _composite(metrics: SegmentMetrics) -> float:
            if metrics.total_trades < 3:
                return -999
            pf = metrics.profit_factor
            if pf == float("inf") or pf > 100:
                pf_normalized = 1.0
            else:
                pf_normalized = pf / (pf + 1)
            profit_norm = metrics.net_profit / (abs(metrics.net_profit) + 1000)
            return metrics.win_rate * 0.4 + pf_normalized * 0.3 + profit_norm * 0.3

        composite_ai = _composite(sc.ai)
        composite_base = _composite(sc.baseline)

        if composite_ai > composite_base:
            sc.ai_better = True
        elif composite_base > composite_ai:
            sc.ai_better = False
        return sc


@dataclass
class AttributionReport:
    symbol: str
    timeframe: str
    baseline_name: str
    by_session: dict[str, SegmentComparison] = field(default_factory=dict)
    by_regime: dict[str, SegmentComparison] = field(default_factory=dict)
    by_edge_bucket: dict[str, SegmentComparison] = field(default_factory=dict)
    ai_outperforms_in: list[str] = field(default_factory=list)
    ai_underperforms_in: list[str] = field(default_factory=list)
    fallback_dominates_in: list[str] = field(default_factory=list)
    equal_performance_in: list[str] = field(default_factory=list)
    overall_score: float = 0.0


def _segment_trades(
    trades: list[BacktestTrade],
    key_fn: callable,
    valid_keys: list[str],
) -> dict[str, list[BacktestTrade]]:
    segmented: dict[str, list[BacktestTrade]] = {k: [] for k in valid_keys}
    for t in trades:
        k = key_fn(t)
        if k in segmented:
            segmented[k].append(t)
    return segmented


class AttributionAnalyzer:
    def generate_report(
        self,
        symbol: str,
        timeframe: str,
        ai_result: BacktestResult,
        baseline_name: str,
        baseline_result: BacktestResult,
    ) -> AttributionReport:
        ai_trades = ai_result.trades
        baseline_trades = baseline_result.trades

        report = AttributionReport(
            symbol=symbol,
            timeframe=timeframe,
            baseline_name=baseline_name,
        )

        # session
        ai_by_session = _segment_trades(
            ai_trades, lambda t: t.trading_session, SESSION_KEYS
        )
        base_by_session = _segment_trades(
            baseline_trades, lambda t: t.trading_session, SESSION_KEYS
        )
        for sk in SESSION_KEYS:
            report.by_session[sk] = SegmentComparison.compare(
                sk, ai_by_session[sk], base_by_session[sk]
            )

        # regime
        ai_by_regime = _segment_trades(
            ai_trades, lambda t: t.market_regime, REGIME_KEYS
        )
        base_by_regime = _segment_trades(
            baseline_trades, lambda t: t.market_regime, REGIME_KEYS
        )
        for rk in REGIME_KEYS:
            report.by_regime[rk] = SegmentComparison.compare(
                rk, ai_by_regime[rk], base_by_regime[rk]
            )

        # edge bucket (AI only - baselines use fixed confidence)
        ai_by_edge = _segment_trades(
            ai_trades, lambda t: _edge_bucket(t.signal_confidence), EDGE_BUCKETS
        )
        base_by_edge = _segment_trades(
            baseline_trades, lambda t: _edge_bucket(t.signal_confidence), EDGE_BUCKETS
        )
        for eb in EDGE_BUCKETS:
            report.by_edge_bucket[eb] = SegmentComparison.compare(
                eb, ai_by_edge[eb], base_by_edge[eb]
            )

        self._classify_segments(report)
        self._compute_overall_score(report)
        return report

    def _classify_segments(self, report: AttributionReport) -> None:
        all_segments: list[tuple[str, str, SegmentComparison]] = []
        for sk, sc in report.by_session.items():
            all_segments.append(("session", sk, sc))
        for rk, sc in report.by_regime.items():
            all_segments.append(("regime", rk, sc))
        for eb, sc in report.by_edge_bucket.items():
            all_segments.append(("edge", eb, sc))

        for seg_type, seg_name, sc in all_segments:
            label = f"{seg_type}:{seg_name}"
            if sc.ai_better is True:
                report.ai_outperforms_in.append(label)
            elif sc.ai_better is False:
                if sc.baseline.total_trades >= 5 and sc.baseline.net_profit > sc.ai.net_profit:
                    report.fallback_dominates_in.append(label)
                else:
                    report.ai_underperforms_in.append(label)
            else:
                if sc.baseline.win_rate > 0.4 and sc.ai.win_rate > 0.4:
                    report.equal_performance_in.append(label)
                elif sc.ai.total_trades == 0 and sc.baseline.total_trades > 0:
                    report.fallback_dominates_in.append(label)
                elif sc.ai.total_trades > 0 and sc.baseline.total_trades == 0:
                    report.ai_outperforms_in.append(label)

    def _compute_overall_score(self, report: AttributionReport) -> float:
        score = 0.0
        count = 0
        for sc in report.by_session.values():
            if sc.ai.total_trades >= 3:
                score += sc.ai_net_profit_delta
                count += 1
        for sc in report.by_regime.values():
            if sc.ai.total_trades >= 3:
                score += sc.ai_net_profit_delta
                count += 1
        for sc in report.by_edge_bucket.values():
            if sc.ai.total_trades >= 3:
                score += sc.ai_net_profit_delta
                count += 1
        report.overall_score = round(score / count, 2) if count > 0 else 0.0
        return report.overall_score


def to_json_serializable(report: AttributionReport) -> dict[str, Any]:
    def _sc_to_dict(sc: SegmentComparison) -> dict[str, Any]:
        return {
            "segment_name": sc.segment_name,
            "ai": {
                "total_trades": sc.ai.total_trades,
                "win_rate": round(sc.ai.win_rate, 4),
                "net_profit": round(sc.ai.net_profit, 2),
                "profit_factor": (
                    round(sc.ai.profit_factor, 4)
                    if sc.ai.profit_factor != float("inf")
                    else None
                ),
                "avg_profit": round(sc.ai.avg_profit, 2),
            },
            "baseline": {
                "total_trades": sc.baseline.total_trades,
                "win_rate": round(sc.baseline.win_rate, 4),
                "net_profit": round(sc.baseline.net_profit, 2),
                "profit_factor": (
                    round(sc.baseline.profit_factor, 4)
                    if sc.baseline.profit_factor != float("inf")
                    else None
                ),
                "avg_profit": round(sc.baseline.avg_profit, 2),
            },
            "ai_net_profit_delta": round(sc.ai_net_profit_delta, 2),
            "ai_win_rate_delta": round(sc.ai_win_rate_delta, 4),
            "ai_better": sc.ai_better,
        }

    return {
        "symbol": report.symbol,
        "timeframe": report.timeframe,
        "baseline_name": report.baseline_name,
        "overall_score": report.overall_score,
        "by_session": {k: _sc_to_dict(v) for k, v in report.by_session.items()},
        "by_regime": {k: _sc_to_dict(v) for k, v in report.by_regime.items()},
        "by_edge_bucket": {k: _sc_to_dict(v) for k, v in report.by_edge_bucket.items()},
        "ai_outperforms_in": report.ai_outperforms_in,
        "ai_underperforms_in": report.ai_underperforms_in,
        "fallback_dominates_in": report.fallback_dominates_in,
        "equal_performance_in": report.equal_performance_in,
    }
