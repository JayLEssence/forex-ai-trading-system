from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from forex_ai_system.analytics.attribution_report import (
    AttributionAnalyzer,
    AttributionReport,
)
from forex_ai_system.backtesting.engine import BacktestEngine, BacktestResult
from forex_ai_system.indicators import TechnicalIndicatorCalculator

STRATEGY_NAMES = [
    "ai_signal_engine",
    "sma_crossover",
    "rsi_only",
    "bollinger_reversion",
    "random",
    "buy_and_hold",
]


@dataclass
class StrategyMetrics:
    total_trades: int = 0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    max_drawdown_pct: float = 0.0
    expectancy: float = 0.0
    avg_trade_duration_bars: float = 0.0
    total_return_pct: float = 0.0
    false_signal_rate: float = 0.0
    net_profit: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    equity_curve: list[float] = field(default_factory=list)
    drawdown_curve: list[float] = field(default_factory=list)


@dataclass
class StatisticalTest:
    test_name: str
    statistic: float
    p_value: float
    significant: bool
    interpretation: str


@dataclass
class ComparisonResult:
    symbol: str
    timeframe: str
    start_date: str
    end_date: str
    strategies: dict[str, StrategyMetrics] = field(default_factory=dict)
    statistical_tests: list[StatisticalTest] = field(default_factory=list)
    best_strategy: str = ""
    ai_ranking: int = 0
    ai_outperforms_baselines: bool = False
    raw_results: dict[str, BacktestResult] = field(default_factory=dict)


def _to_metrics(bt: BacktestResult) -> StrategyMetrics:
    total = bt.total_trades
    false_signals = sum(1 for t in bt.trades if getattr(t, "exit_reason", "") == "false_signal")
    return StrategyMetrics(
        total_trades=total,
        win_rate=bt.win_rate,
        profit_factor=bt.profit_factor if bt.profit_factor != float("inf") else 0.0,
        sharpe_ratio=bt.sharpe_ratio,
        sortino_ratio=bt.sortino_ratio,
        max_drawdown_pct=bt.max_drawdown_percent,
        expectancy=bt.expected_payoff,
        avg_trade_duration_bars=bt.average_bars_held,
        total_return_pct=bt.total_return_percent,
        false_signal_rate=false_signals / total if total > 0 else 0,
        net_profit=bt.net_profit,
        avg_win=bt.average_win,
        avg_loss=bt.average_loss,
        equity_curve=bt.equity_curve,
        drawdown_curve=bt.drawdown_curve,
    )


class BaselineComparator:
    def __init__(self):
        self.engine = BacktestEngine()
        self.indicator_calc = TechnicalIndicatorCalculator()

    async def run_comparison(
        self,
        symbol: str,
        timeframe: str = "1h",
        days: int = 90,
        initial_balance: float = 10000.0,
    ) -> ComparisonResult:
        from datetime import UTC, timedelta

        end = datetime.now(UTC)
        start = end - timedelta(days=days)

        df = await self.engine._load_historical_data(symbol, timeframe, start, end)
        if df is None or df.empty:
            raise ValueError(f"No historical data for {symbol} {timeframe}")

        strategies: dict[str, StrategyMetrics] = {}
        strategy_runners: dict[str, Callable] = {
            "ai_signal_engine": self._ai_strategy,
            "sma_crossover": self._sma_crossover_strategy,
            "rsi_only": self._rsi_strategy,
            "bollinger_reversion": self._bollinger_strategy,
            "random": self._random_strategy,
            "buy_and_hold": self._buy_and_hold_strategy,
        }

        raw_results: dict[str, BacktestResult] = {}
        for name, func in strategy_runners.items():
            bt_result = await self.engine.run(
                strategy_func=func,
                symbol=symbol,
                timeframe=timeframe,
                start_date=start,
                end_date=end,
                initial_balance=initial_balance,
            )
            metrics = _to_metrics(bt_result)
            strategies[name] = metrics
            raw_results[name] = bt_result

        result = ComparisonResult(
            symbol=symbol,
            timeframe=timeframe,
            start_date=start.isoformat(),
            end_date=end.isoformat(),
            strategies=strategies,
            raw_results=raw_results,
        )

        result.statistical_tests = self._run_statistical_tests(strategies)
        result.best_strategy = self._find_best(strategies)
        result.ai_ranking = self._rank_ai(strategies)
        result.ai_outperforms_baselines = self._check_ai_superiority(strategies)

        return result

    def _ai_strategy(self, df: pd.DataFrame, params: Any = None) -> dict[str, Any]:
        try:
            indicators = self.indicator_calc.calculate_all(df)
            signals = indicators.get("signals", {})
            summary = indicators.get("summary", {})

            buy_count = sum(1 for s in signals.values() if s == "buy")
            sell_count = sum(1 for s in signals.values() if s == "sell")

            rsi = indicators.get("rsi", 50)
            ema_signal = indicators.get("ema_signal", "neutral")
            adx = indicators.get("adx", 0)
            atr = indicators.get("atr", 0.001)

            confidence = 0.5
            direction = "neutral"
            edge = 0

            if buy_count > sell_count and buy_count >= 2:
                direction = "buy"
                confidence = 0.5 + min(buy_count * 0.08, 0.35)
                if ema_signal == "buy":
                    confidence = min(confidence + 0.1, 0.95)
                if 30 <= rsi <= 50:
                    confidence = min(confidence + 0.08, 0.95)
                edge = int(confidence * 100)
            elif sell_count > buy_count and sell_count >= 2:
                direction = "sell"
                confidence = 0.5 + min(sell_count * 0.08, 0.35)
                if ema_signal == "sell":
                    confidence = min(confidence + 0.1, 0.95)
                if 50 <= rsi <= 70:
                    confidence = min(confidence + 0.08, 0.95)
                edge = int(confidence * 100)

            if adx < 20:
                confidence *= 0.85
                edge = int(edge * 0.85)

            if direction == "neutral":
                neutral_signal = summary.get("overall_signal", "neutral")
                if neutral_signal in ("buy", "sell"):
                    direction = neutral_signal
                    confidence = 0.5

            entry = df["close"].iloc[-1]
            if direction == "buy":
                sl = entry - (atr * 1.5)
                tp = entry + (atr * 3.0)
            elif direction == "sell":
                sl = entry + (atr * 1.5)
                tp = entry - (atr * 3.0)
            else:
                return {"action": "hold"}

            if confidence < 0.35:
                return {"action": "hold"}

            return {
                "action": direction,
                "stop_loss": round(sl, 5),
                "take_profit": round(tp, 5),
                "confidence": round(confidence, 4),
            }
        except Exception:
            return {"action": "hold"}

    def _sma_crossover_strategy(self, df: pd.DataFrame, params: Any = None) -> dict[str, Any]:
        try:
            if len(df) < 50:
                return {"action": "hold"}
            close = df["close"]
            sma_20 = close.rolling(20).mean()
            sma_50 = close.rolling(50).mean()
            if pd.isna(sma_20.iloc[-1]) or pd.isna(sma_50.iloc[-1]):
                return {"action": "hold"}
            prev_20 = sma_20.iloc[-2] if len(sma_20) > 1 else sma_20.iloc[-1]
            prev_50 = sma_50.iloc[-2] if len(sma_50) > 1 else sma_50.iloc[-1]
            if prev_20 <= prev_50 and sma_20.iloc[-1] > sma_50.iloc[-1]:
                entry = close.iloc[-1]
                atr_val = self._calc_atr(df)
                return {
                    "action": "buy",
                    "stop_loss": round(entry - atr_val * 2, 5),
                    "take_profit": round(entry + atr_val * 4, 5),
                    "confidence": 0.65,
                }
            if prev_20 >= prev_50 and sma_20.iloc[-1] < sma_50.iloc[-1]:
                entry = close.iloc[-1]
                atr_val = self._calc_atr(df)
                return {
                    "action": "sell",
                    "stop_loss": round(entry + atr_val * 2, 5),
                    "take_profit": round(entry - atr_val * 4, 5),
                    "confidence": 0.65,
                }
            return {"action": "hold"}
        except Exception:
            return {"action": "hold"}

    def _rsi_strategy(self, df: pd.DataFrame, params: Any = None) -> dict[str, Any]:
        try:
            indicators = self.indicator_calc.calculate_all(df)
            rsi = indicators.get("rsi", 50)
            atr_val = indicators.get("atr", 0.001)
            entry = df["close"].iloc[-1]
            if rsi < 30:
                return {
                    "action": "buy",
                    "stop_loss": round(entry - atr_val * 2, 5),
                    "take_profit": round(entry + atr_val * 3, 5),
                    "confidence": 0.6,
                }
            if rsi > 70:
                return {
                    "action": "sell",
                    "stop_loss": round(entry + atr_val * 2, 5),
                    "take_profit": round(entry - atr_val * 3, 5),
                    "confidence": 0.6,
                }
            return {"action": "hold"}
        except Exception:
            return {"action": "hold"}

    def _bollinger_strategy(self, df: pd.DataFrame, params: Any = None) -> dict[str, Any]:
        try:
            indicators = self.indicator_calc.calculate_all(df)
            bb_signal = indicators.get("bb_signal", "neutral")
            bb_pos = indicators.get("bb_position", 0.5)
            atr_val = indicators.get("atr", 0.001)
            entry = df["close"].iloc[-1]
            if bb_signal == "buy" and bb_pos <= 0.05:
                return {
                    "action": "buy",
                    "stop_loss": round(entry - atr_val * 2, 5),
                    "take_profit": round(entry + atr_val * 3, 5),
                    "confidence": 0.55,
                }
            if bb_signal == "sell" and bb_pos >= 0.95:
                return {
                    "action": "sell",
                    "stop_loss": round(entry + atr_val * 2, 5),
                    "take_profit": round(entry - atr_val * 3, 5),
                    "confidence": 0.55,
                }
            return {"action": "hold"}
        except Exception:
            return {"action": "hold"}

    def _random_strategy(self, df: pd.DataFrame, params: Any = None) -> dict[str, Any]:
        if len(df) < 50 or random.random() > 0.05:
            return {"action": "hold"}
        entry = df["close"].iloc[-1]
        atr_val = self._calc_atr(df)
        direction = random.choice(["buy", "sell"])
        if direction == "buy":
            return {
                "action": "buy",
                "stop_loss": round(entry - atr_val * 2, 5),
                "take_profit": round(entry + atr_val * 3, 5),
                "confidence": 0.5,
            }
        return {
            "action": "sell",
            "stop_loss": round(entry + atr_val * 2, 5),
            "take_profit": round(entry - atr_val * 3, 5),
            "confidence": 0.5,
        }

    def _buy_and_hold_strategy(self, df: pd.DataFrame, params: Any = None) -> dict[str, Any]:
        if len(df) < 60:
            return {"action": "hold"}
        if len(df) == 60:
            entry = df["close"].iloc[-1]
            atr_val = self._calc_atr(df)
            return {
                "action": "buy",
                "stop_loss": round(entry - atr_val * 10, 5),
                "take_profit": round(entry + atr_val * 50, 5),
                "confidence": 0.5,
            }
        return {"action": "hold"}

    def _calc_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        try:
            high, low, close = df["high"], df["low"], df["close"]
            tr = pd.concat([
                high - low,
                (high - close.shift()).abs(),
                (low - close.shift()).abs(),
            ], axis=1).max(axis=1)
            return float(tr.rolling(period).mean().iloc[-1]) if not tr.empty else 0.001
        except Exception:
            return 0.001

    def _run_statistical_tests(
        self, strategies: dict[str, StrategyMetrics]
    ) -> list[StatisticalTest]:
        tests: list[StatisticalTest] = []
        ai_metrics = strategies.get("ai_signal_engine")
        if ai_metrics is None or ai_metrics.total_trades < 2:
            tests.append(StatisticalTest(
                "paired_t_test", 0.0, 1.0, False,
                "Insufficient AI trades for testing",
            ))
            return tests
        ai_equity = ai_metrics.equity_curve
        if len(ai_equity) < 5:
            return tests
        ai_returns = pd.Series(ai_equity).pct_change().dropna().values
        for name, metrics in strategies.items():
            if name == "ai_signal_engine" or metrics.total_trades < 2:
                continue
            baseline_returns = pd.Series(metrics.equity_curve).pct_change().dropna().values
            min_len = min(len(ai_returns), len(baseline_returns))
            if min_len < 5:
                continue
            a, b = ai_returns[:min_len], baseline_returns[:min_len]
            try:
                t_stat, p_val = scipy_stats.ttest_rel(a, b, alternative="greater")
            except (ValueError, ZeroDivisionError):
                t_stat, p_val = 0.0, 1.0
            significant = p_val < 0.05
            if t_stat > 0 and significant:
                interp = f"AI significantly outperforms {name} (p={p_val:.4f})"
            elif t_stat > 0:
                interp = f"AI trending better than {name} but not significant (p={p_val:.4f})"
            else:
                interp = f"{name} matches or exceeds AI performance (p={p_val:.4f})"
            tests.append(StatisticalTest(
                test_name=f"paired_t_test_ai_vs_{name}",
                statistic=round(float(t_stat), 4),
                p_value=round(float(p_val), 4),
                significant=significant,
                interpretation=interp,
            ))
        bootstrap = self._bootstrap_test(ai_metrics, strategies)
        if bootstrap:
            tests.append(bootstrap)
        return tests

    def _bootstrap_test(
        self, ai: StrategyMetrics, strategies: dict[str, StrategyMetrics]
    ) -> StatisticalTest | None:
        ai_ret = ai.total_return_pct
        baseline_returns = [
            m.total_return_pct
            for n, m in strategies.items()
            if n != "ai_signal_engine" and m.total_trades > 0
        ]
        if not baseline_returns:
            return None
        n_bootstrap = 1000
        count_superior = 0
        rng = np.random.default_rng(42)
        for _ in range(n_bootstrap):
            sample = rng.choice(baseline_returns, size=len(baseline_returns), replace=True)
            if ai_ret > float(np.mean(sample)):
                count_superior += 1
        prob = count_superior / n_bootstrap
        return StatisticalTest(
            test_name="bootstrap_superiority",
            statistic=round(prob, 4),
            p_value=round(1.0 - prob, 4),
            significant=prob > 0.95,
            interpretation=f"AI outperforms baselines in {prob:.0%} of bootstrap trials",
        )

    def _find_best(self, strategies: dict[str, StrategyMetrics]) -> str:
        best = ""
        best_score = -float("inf")
        for name, m in strategies.items():
            if m.total_trades == 0:
                continue
            score = (
                m.sharpe_ratio * 0.3
                + m.win_rate * 0.25
                + (m.profit_factor / (m.profit_factor + 1)) * 0.25
                - (m.max_drawdown_pct / 100) * 0.2
            )
            if score > best_score:
                best_score = score
                best = name
        return best

    def _rank_ai(self, strategies: dict[str, StrategyMetrics]) -> int:
        if "ai_signal_engine" not in strategies:
            return 999
        scores = [
            (n, self._composite_score(m))
            for n, m in strategies.items()
            if m.total_trades > 0
        ]
        scores.sort(key=lambda x: x[1], reverse=True)
        for i, (name, _) in enumerate(scores):
            if name == "ai_signal_engine":
                return i + 1
        return len(scores)

    def _check_ai_superiority(self, strategies: dict[str, StrategyMetrics]) -> bool:
        ai = strategies.get("ai_signal_engine")
        if ai is None or ai.total_trades == 0:
            return False
        for test in self._run_statistical_tests(strategies):
            if "significantly outperforms" in test.interpretation:
                return True
        return False

    async def generate_attribution_report(
        self,
        symbol: str,
        timeframe: str = "1h",
        days: int = 90,
        initial_balance: float = 10000.0,
    ) -> dict[str, AttributionReport | str]:
        comparison = await self.run_comparison(symbol, timeframe, days, initial_balance)
        ai_raw = comparison.raw_results.get("ai_signal_engine")
        if ai_raw is None or ai_raw.total_trades == 0:
            return {"error": "AI engine produced no trades for attribution analysis"}

        analyzer = AttributionAnalyzer()
        baseline_names = [n for n in STRATEGY_NAMES if n != "ai_signal_engine"]
        reports: dict[str, AttributionReport] = {}
        for bl_name in baseline_names:
            bl_raw = comparison.raw_results.get(bl_name)
            if bl_raw is None or bl_raw.total_trades == 0:
                continue
            report = analyzer.generate_report(
                symbol=symbol,
                timeframe=timeframe,
                ai_result=ai_raw,
                baseline_name=bl_name,
                baseline_result=bl_raw,
            )
            reports[bl_name] = report

        return {"reports": reports, "comparison": comparison}

    def _composite_score(self, m: StrategyMetrics) -> float:
        if m.total_trades == 0:
            return -float("inf")
        return (
            m.sharpe_ratio * 0.3
            + m.win_rate * 0.25
            + (m.profit_factor / (m.profit_factor + 1)) * 0.25
            - (m.max_drawdown_pct / 100) * 0.2
        )
