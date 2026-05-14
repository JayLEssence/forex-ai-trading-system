from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loguru import logger

from forex_ai_system.validation.go_no_go import GoNoGoDecision, GoNoGoEngine
from forex_ai_system.validation.paper_trading_manager import PaperTradingManager
from forex_ai_system.validation.readiness_scorer import ReadinessScorer

REPORTS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "reports" / "daily"


class DailyValidationReporter:
    def __init__(
        self,
        paper_manager: PaperTradingManager | None = None,
        scorer: ReadinessScorer | None = None,
        go_no_go: GoNoGoEngine | None = None,
    ):
        self._paper = paper_manager
        self._scorer = scorer or ReadinessScorer()
        self._go_no_go = go_no_go or GoNoGoEngine()

    async def generate_today(self) -> dict[str, Any]:
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        report = await self._build_report(today)
        self._save(report, today)
        return report

    async def generate_for_date(self, date_str: str) -> dict[str, Any]:
        report = await self._build_report(date_str)
        return report

    async def _build_report(self, date_str: str) -> dict[str, Any]:
        session_data = self._get_session_data()
        trades = session_data.get("trades", [])
        day_trades = [t for t in trades if t.get("timestamp", "").startswith(date_str)]

        total = len(day_trades)
        wins = sum(1 for t in day_trades if t.get("outcome") == "win")
        losses = sum(1 for t in day_trades if t.get("outcome") == "loss")
        day_pnl = sum(t.get("pnl", 0) for t in day_trades)
        win_rate = wins / max(1, total) * 100

        drawdown = session_data.get("max_drawdown_pct", 0)
        balance = session_data.get("current_balance", 0)
        initial = session_data.get("initial_balance", 10000)
        total_return = (balance - initial) / max(1, initial) * 100

        win_pnls = [t.get("pnl", 0) for t in day_trades if t.get("pnl", 0) > 0]
        loss_pnls = [t.get("pnl", 0) for t in day_trades if t.get("pnl", 0) < 0]

        strategy_perf = self._compute_strategy_performance(day_trades)
        session_perf = self._compute_session_performance(day_trades)
        regime_perf = self._compute_regime_performance(day_trades)
        failure_reasons = self._compute_failure_reasons(day_trades)

        go_no_go_result = self._go_no_go.evaluate(
            max_drawdown_pct=drawdown,
            last_7d_win_rate=win_rate / 100,
            last_7d_return_pct=total_return,
            consecutive_losses=losses,
            risk_of_ruin_pct=self._estimate_ruin(balance, initial),
        )
        readiness_score = go_no_go_result.readiness_score

        top_failures = sorted(
            failure_reasons.items(), key=lambda x: x[1], reverse=True,
        )[:5]

        return {
            "date": date_str,
            "generated_at": datetime.now(UTC).isoformat(),
            "summary": {
                "total_trades": total,
                "winning_trades": wins,
                "losing_trades": losses,
                "win_rate_pct": round(win_rate, 1),
                "total_pnl": round(day_pnl, 2),
                "avg_win": round(sum(win_pnls) / max(1, len(win_pnls)), 2),
                "avg_loss": round(sum(loss_pnls) / max(1, len(loss_pnls)), 2),
                "max_drawdown_pct": round(drawdown, 2),
                "total_return_pct": round(total_return, 2),
                "current_balance": round(balance, 2),
            },
            "strategy_performance": strategy_perf,
            "session_performance": session_perf,
            "regime_performance": regime_perf,
            "top_failure_reasons": [
                {"reason": r, "count": c} for r, c in top_failures
            ],
            "readiness": {
                "score": round(readiness_score, 2),
                "decision": go_no_go_result.decision.value,
                "reasons": go_no_go_result.reasons,
            },
            "recommended_action": self._recommend_action(
                go_no_go_result.decision, readiness_score, drawdown, win_rate,
            ),
        }

    def _get_session_data(self) -> dict[str, Any]:
        if self._paper and self._paper.session:
            return self._paper.session.to_dict()
        return {}

    def _compute_strategy_performance(
        self, trades: list[dict[str, Any]],
    ) -> dict[str, Any]:
        by_strategy: dict[str, list[float]] = {}
        for t in trades:
            strat = t.get("signal_id", "unknown").split("_")[0]
            by_strategy.setdefault(strat, []).append(t.get("pnl", 0))
        return {
            s: {
                "trades": len(pnls),
                "pnl": round(sum(pnls), 2),
                "avg": round(sum(pnls) / max(1, len(pnls)), 2),
            }
            for s, pnls in by_strategy.items()
        }

    def _compute_session_performance(
        self, trades: list[dict[str, Any]],
    ) -> dict[str, Any]:
        by_session: dict[str, list[float]] = {}
        for t in trades:
            ts = t.get("timestamp", "")
            hour = int(ts[11:13]) if len(ts) > 13 else 0
            if 0 <= hour < 9:
                sess = "asian"
            elif 9 <= hour < 13:
                sess = "london_open"
            elif 13 <= hour < 17:
                sess = "london_ny_overlap"
            elif 17 <= hour < 22:
                sess = "ny"
            else:
                sess = "off_hours"
            by_session.setdefault(sess, []).append(t.get("pnl", 0))
        return {
            s: {
                "trades": len(pnls),
                "pnl": round(sum(pnls), 2),
                "avg": round(sum(pnls) / max(1, len(pnls)), 2),
            }
            for s, pnls in by_session.items()
        }

    def _compute_regime_performance(
        self, trades: list[dict[str, Any]],
    ) -> dict[str, Any]:
        by_regime: dict[str, list[float]] = {}
        for t in trades:
            regime = t.get("regime", "unknown")
            by_regime.setdefault(regime, []).append(t.get("pnl", 0))
        return {
            r: {
                "trades": len(pnls),
                "pnl": round(sum(pnls), 2),
                "avg": round(sum(pnls) / max(1, len(pnls)), 2),
            }
            for r, pnls in by_regime.items()
        }

    def _compute_failure_reasons(
        self, trades: list[dict[str, Any]],
    ) -> dict[str, int]:
        reasons: dict[str, int] = {}
        for t in trades:
            if t.get("outcome") == "loss":
                lat = t.get("latency_ms", 0)
                slip = abs(t.get("slippage", 0))
                if slip > 0.001:
                    reasons["high_slippage"] = reasons.get("high_slippage", 0) + 1
                if lat > 200:
                    reasons["high_latency"] = reasons.get("high_latency", 0) + 1
                dir_change = t.get("direction", "")
                if dir_change == "sell" and t.get("pnl", 0) < 0:
                    reasons["wrong_direction"] = (
                        reasons.get("wrong_direction", 0) + 1
                    )
        if not reasons:
            reasons["none"] = 0
        return reasons

    def _estimate_ruin(self, balance: float, initial: float) -> float:
        if initial <= 0:
            return 0.0
        dd = (initial - balance) / initial * 100
        if dd > 30:
            return min(100.0, dd * 1.5)
        if dd > 15:
            return min(80.0, dd * 1.2)
        return max(0.0, dd * 0.5)

    def _recommend_action(
        self,
        decision: GoNoGoDecision,
        score: float,
        drawdown: float,
        win_rate: float,
    ) -> str:
        if decision == GoNoGoDecision.GO:
            return "Proceed with paper trading. Monitor daily."
        if decision == GoNoGoDecision.NO_GO:
            reasons = []
            if score < 50:
                reasons.append("Improve readiness score")
            if drawdown > 20:
                reasons.append("Reduce drawdown")
            if win_rate < 40:
                reasons.append("Improve win rate")
            return "Do not trade. " + "; ".join(reasons) if reasons else "Do not trade."
        reasons = []
        if score < 70:
            reasons.append("Aim for 70+ readiness")
        if drawdown > 15:
            reasons.append("Reduce drawdown below 15%")
        if win_rate < 50:
            reasons.append("Aim for 50%+ win rate")
        msg = "; ".join(reasons) if reasons else "Continue monitoring"
        return f"Hold. {msg}"

    def _save(self, report: dict[str, Any], date_str: str) -> None:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        json_path = REPORTS_DIR / f"{date_str}_metrics.json"
        json_path.write_text(json.dumps(report, indent=2, default=str))
        md = self._render_markdown(report)
        md_path = REPORTS_DIR / f"{date_str}_report.md"
        md_path.write_text(md)
        logger.info("Daily report saved: {} / {}", json_path, md_path)

    def _render_markdown(self, report: dict[str, Any]) -> str:
        s = report["summary"]
        r = report["readiness"]
        lines = [
            f"# Daily Validation Report: {report['date']}",
            "",
            f"**Generated:** {report['generated_at']}",
            f"**Readiness Score:** {r['score']}/100",
            f"**Decision:** {r['decision']}",
            "",
            "## Daily Summary",
            "",
            "| Metric | Value |",
            "|--------|-------|",
            f"| Total Trades | {s['total_trades']} |",
            f"| Wins | {s['winning_trades']} |",
            f"| Losses | {s['losing_trades']} |",
            f"| Win Rate | {s['win_rate_pct']}% |",
            f"| Total PnL | ${s['total_pnl']:.2f} |",
            f"| Max Drawdown | {s['max_drawdown_pct']}% |",
            f"| Total Return | {s['total_return_pct']}% |",
            f"| Balance | ${s['current_balance']:.2f} |",
            "",
            "## Readiness Breakdown",
            "",
        ]
        for reason in r.get("reasons", []):
            lines.append(f"- {reason}")
        lines.extend([
            "",
            "## Recommended Action",
            "",
            report.get("recommended_action", ""),
            "",
        ])
        if report.get("top_failure_reasons"):
            lines.extend([
                "## Top Failure Reasons",
                "",
                "| Reason | Count |",
                "|--------|-------|",
            ])
            for fr in report["top_failure_reasons"]:
                lines.append(f"| {fr['reason']} | {fr['count']} |")
            lines.append("")
        return "\n".join(lines)


_reporter: DailyValidationReporter | None = None


def get_reporter() -> DailyValidationReporter:
    global _reporter
    if _reporter is None:
        _reporter = DailyValidationReporter()
    return _reporter
