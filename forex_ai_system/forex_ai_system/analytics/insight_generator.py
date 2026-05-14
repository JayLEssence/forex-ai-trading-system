from __future__ import annotations

from forex_ai_system.database.repositories.validation_repository import ValidationRepository


class InsightGenerator:
    def __init__(self):
        self.repo = ValidationRepository()

    async def generate_insights(self) -> list[dict[str, str]]:
        metrics = await self.repo.get_metrics_snapshot(hours=168)
        if metrics is None:
            return [{"type": "info", "message": "Not enough validation data for insights yet."}]

        insights: list[dict[str, str]] = []

        wr = metrics.get("win_rate", 0)
        if wr > 0.6:
            insights.append({
                "type": "positive",
                "message": f"Overall win rate of {wr:.1%} exceeds 60% threshold — signal engine is adding alpha.",
            })
        elif wr < 0.45:
            insights.append({
                "type": "warning",
                "message": f"Win rate of {wr:.1%} is below 45% — consider reviewing signal thresholds.",
            })
        else:
            insights.append({
                "type": "info",
                "message": f"Win rate of {wr:.1%} is within expected range.",
            })

        edge_corr = metrics.get("edge_correlation", 0)
        if edge_corr > 0.3:
            insights.append({
                "type": "positive",
                "message": f"Edge strength score correlates with success (r={edge_corr:.2f}) — score is trustworthy.",
            })
        elif edge_corr < 0.1:
            insights.append({
                "type": "warning",
                "message": f"Edge score shows low correlation with actual outcomes (r={edge_corr:.2f}) — calibration may be needed.",
            })

        fallback_wr = metrics.get("fallback_win_rate")
        if fallback_wr is not None:
            main_wr = metrics.get("win_rate", 0)
            if fallback_wr < main_wr - 0.05:
                insights.append({
                    "type": "negative",
                    "message": f"Fallback-driven signals underperform by {(main_wr - fallback_wr) * 100:.0f}% vs primary signals.",
                })

        session_data = metrics.get("session_data", {})
        if isinstance(session_data, dict):
            best_session = max(session_data.items(), key=lambda x: x[1].get("win_rate", 0)) if session_data else None
            worst_session = min(session_data.items(), key=lambda x: x[1].get("win_rate", 0)) if session_data else None
            if best_session:
                insights.append({
                    "type": "info",
                    "message": f"Best-performing session: {best_session[0]} ({best_session[1].get('win_rate', 0):.1%} win rate).",
                })
            if worst_session and worst_session[0] != (best_session[0] if best_session else None):
                insights.append({
                    "type": "warning",
                    "message": f"Worst-performing session: {worst_session[0]} ({worst_session[1].get('win_rate', 0):.1%} win rate).",
                })

        calib_error = metrics.get("confidence_calibration_error", 0)
        if calib_error > 0.15:
            insights.append({
                "type": "warning",
                "message": f"Confidence calibration error of {calib_error:.0%} — confidence scores do not match actual outcomes.",
            })

        edge_analysis = await self.repo.get_edge_score_analysis()
        if edge_analysis:
            high_edge = edge_analysis.get("80-100", {})
            if high_edge.get("win_rate", 0) > 0.65:
                insights.append({
                    "type": "positive",
                    "message": f"Signals with edge score > 80 achieved {high_edge['win_rate']:.0%} win rate (n={high_edge.get('total', 0)}).",
                })

        fpr = metrics.get("false_positive_rate", 0)
        if fpr > 0.4:
            insights.append({
                "type": "warning",
                "message": f"False positive rate is {fpr:.0%} — consider tightening entry criteria.",
            })

        return insights

    async def summary_text(self) -> str:
        insights = await self.generate_insights()
        if not insights:
            return "No validation data available."
        lines = []
        for ins in insights:
            prefix = {"positive": "✅", "warning": "⚠️", "negative": "🔴", "info": "ℹ️"}.get(ins["type"], "•")
            lines.append(f"{prefix} {ins['message']}")
        return "\n".join(lines)
