from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np

from forex_ai_system.database.models.validation import SignalOutcome
from forex_ai_system.database.repositories.validation_repository import ValidationRepository


class MetricsCalculator:
    async def compute_performance(
        self, repo: ValidationRepository, symbol: str | None = None
    ) -> dict[str, Any]:
        signals, total = await repo.get_signals(symbol=symbol, limit=10000)
        if not signals:
            return self._empty_metrics()

        results = [s for s in signals if s.get("overall_outcome") != SignalOutcome.PENDING.value]
        if not results:
            return self._empty_metrics()

        win = sum(1 for s in results if s["overall_outcome"] == SignalOutcome.CORRECT.value)
        loss = sum(1 for s in results if s["overall_outcome"] == SignalOutcome.INCORRECT.value)
        neutral = sum(1 for s in results if s["overall_outcome"] == SignalOutcome.NEUTRAL.value)
        partial = sum(1 for s in results if s["overall_outcome"] == SignalOutcome.PARTIAL_SUCCESS.value)

        total_decided = win + loss + partial
        win_rate = win / total_decided if total_decided > 0 else 0
        loss_rate = loss / total_decided if total_decided > 0 else 0
        neutral_rate = neutral / len(results) if results else 0

        confidences = [s.get("confidence", 0.5) for s in results]
        edges = [s.get("edge_strength_score", 0) for s in results]
        avg_confidence = float(np.mean(confidences)) if confidences else 0.5
        avg_edge = float(np.mean(edges)) if edges else 0

        win_conf = [results[i].get("confidence", 0.5) for i in range(len(results)) if results[i]["overall_outcome"] == SignalOutcome.CORRECT.value]
        loss_conf = [results[i].get("confidence", 0.5) for i in range(len(results)) if results[i]["overall_outcome"] == SignalOutcome.INCORRECT.value]
        avg_win_conf = float(np.mean(win_conf)) if win_conf else 0
        avg_loss_conf = float(np.mean(loss_conf)) if loss_conf else 0

        false_positives = sum(
            1 for s in results
            if s["overall_outcome"] == SignalOutcome.INCORRECT.value
            and s.get("direction") != "neutral"
        )
        non_neutral = sum(1 for s in results if s.get("direction") != "neutral")
        false_positive_rate = false_positives / non_neutral if non_neutral > 0 else 0

        fallback_signals = [s for s in results if "fallback" in (s.get("decision_method") or "")]
        fallback_win = sum(
            1 for s in fallback_signals
            if s["overall_outcome"] == SignalOutcome.CORRECT.value
        )
        fallback_win_rate = fallback_win / len(fallback_signals) if fallback_signals else None

        _edge_corr = self._correlate(edges, [1 if s["overall_outcome"] == SignalOutcome.CORRECT.value else 0 for s in results])

        session_acc = await self._session_accuracy(repo, symbol)
        symbol_acc = None
        if symbol is None:
            symbol_acc = await self._symbol_accuracy(repo)

        precision = win / (win + false_positives) if (win + false_positives) > 0 else 0

        avg_return = 0
        profit_factor = 0
        if results:
            returns = []
            for s in results:
                outcomes = s.get("outcomes", [])
                for o in outcomes:
                    if o.get("outcome") in (SignalOutcome.CORRECT.value, SignalOutcome.PARTIAL_SUCCESS.value):
                        returns.append(o.get("price_change_pct", 0) * 100)
            if returns:
                avg_return = float(np.mean(returns))
                pos_returns = sum(r for r in returns if r > 0)
                neg_returns = abs(sum(r for r in returns if r < 0))
                profit_factor = pos_returns / neg_returns if neg_returns > 0 else float("inf")

        return {
            "symbol": symbol or "all",
            "period_hours": 24,
            "total_signals": len(results),
            "win_count": win,
            "loss_count": loss,
            "neutral_count": neutral,
            "partial_count": partial,
            "win_rate": round(win_rate, 4),
            "loss_rate": round(loss_rate, 4),
            "neutral_rate": round(neutral_rate, 4),
            "avg_confidence": round(avg_confidence, 4),
            "avg_edge_strength": round(avg_edge, 2),
            "avg_win_confidence": round(avg_win_conf, 4),
            "avg_loss_confidence": round(avg_loss_conf, 4),
            "precision": round(precision, 4),
            "false_positive_rate": round(false_positive_rate, 4),
            "edge_correlation": round(_edge_corr, 4),
            "profit_factor": round(profit_factor, 4) if profit_factor != float("inf") else None,
            "avg_return_pct": round(avg_return, 4),
            "fallback_signal_count": len(fallback_signals),
            "fallback_win_rate": round(fallback_win_rate, 4) if fallback_win_rate is not None else None,
            "session_accuracy": session_acc,
            "symbol_accuracy": symbol_acc,
        }

    async def compute_dashboard(self, repo: ValidationRepository) -> dict[str, Any]:
        global_perf = await self.compute_performance(repo, symbol=None)
        edge_analysis = await repo.get_edge_score_analysis()

        signals, total = await repo.get_signals(limit=50)
        recent_signals = []
        for s in signals[:20]:
            recent_signals.append({
                "id": s["id"],
                "symbol": s["symbol"],
                "direction": s["direction"],
                "confidence": s["confidence"],
                "edge_strength_score": s["edge_strength_score"],
                "generated_at": s["generated_at"].isoformat() if hasattr(s["generated_at"], "isoformat") else str(s["generated_at"]),
                "overall_outcome": s.get("overall_outcome", SignalOutcome.PENDING.value),
            })

        return {
            "global_metrics": global_perf,
            "edge_score_analysis": edge_analysis,
            "recent_signals": recent_signals,
            "total_signals_tracked": total,
        }

    async def _session_accuracy(
        self, repo: ValidationRepository, symbol: str | None = None
    ) -> dict[str, Any]:
        signals, _ = await repo.get_signals(symbol=symbol, limit=5000)
        sessions: dict[str, dict[str, int]] = {}
        for s in signals:
            if s.get("overall_outcome") == SignalOutcome.PENDING.value:
                continue
            gen_at = s.get("generated_at")
            if hasattr(gen_at, "hour"):
                hour = gen_at.hour
            else:
                try:
                    hour = datetime.fromisoformat(str(gen_at)).hour
                except (ValueError, TypeError):
                    continue
            session = _session_from_hour(hour)
            if session not in sessions:
                sessions[session] = {"total": 0, "correct": 0}
            sessions[session]["total"] += 1
            if s["overall_outcome"] == SignalOutcome.CORRECT.value:
                sessions[session]["correct"] += 1

        return {
            s: {
                "total": v["total"],
                "correct": v["correct"],
                "win_rate": round(v["correct"] / v["total"], 4) if v["total"] > 0 else 0,
            }
            for s, v in sorted(sessions.items())
        }

    async def _symbol_accuracy(self, repo: ValidationRepository) -> dict[str, Any]:
        symbols = await repo.get_all_symbols()
        result = {}
        for sym in symbols:
            perf = await self.compute_performance(repo, symbol=sym)
            result[sym] = {
                "total": perf["total_signals"],
                "win_rate": perf["win_rate"],
                "avg_confidence": perf["avg_confidence"],
                "avg_edge": perf["avg_edge_strength"],
            }
        return result

    def _correlate(self, x: list[float], y: list[float]) -> float:
        if len(x) < 3 or len(y) < 3:
            return 0.0
        try:
            return float(np.corrcoef(x, y)[0, 1])
        except Exception:
            return 0.0

    def _empty_metrics(self) -> dict[str, Any]:
        return {
            "total_signals": 0,
            "win_rate": 0,
            "loss_rate": 0,
            "avg_confidence": 0,
            "avg_edge_strength": 0,
            "false_positive_rate": 0,
            "precision": 0,
            "edge_correlation": 0,
            "message": "No validation data available yet",
        }


def _session_from_hour(hour: int) -> str:
    if 0 <= hour < 6:
        return "asian"
    if 6 <= hour < 12:
        return "london"
    if 12 <= hour < 18:
        return "london_ny_overlap"
    return "ny_afternoon"
