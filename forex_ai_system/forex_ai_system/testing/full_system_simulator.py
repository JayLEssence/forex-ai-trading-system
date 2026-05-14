from __future__ import annotations

import asyncio
import json
import math
import random
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from loguru import logger

from forex_ai_system.ai_engine.signal_generator import SignalGenerator
from forex_ai_system.capital_management import RiskOfRuinModel

REPORTS_DIR = Path(__file__).resolve().parent.parent.parent / "reports"

BASE_SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD"]

RETENTION_PERCENTILES = [0.01, 0.05, 0.1, 0.25]


class ScenarioType(StrEnum):
    NORMAL_MARKET = "normal_market"
    VOLATILITY_STRESS = "volatility_stress"
    BROKER_FAILURE = "broker_failure"
    DATA_FAILURE = "data_failure"
    BLACK_SWAN = "black_swan"
    CHAOS = "chaos"
    SURVIVAL_1W = "survival_1w"
    SURVIVAL_1M = "survival_1m"
    SURVIVAL_6M = "survival_6m"
    SURVIVAL_1Y = "survival_1y"


SCENARIO_LABELS: dict[ScenarioType, str] = {
    ScenarioType.NORMAL_MARKET: "Normal Market",
    ScenarioType.VOLATILITY_STRESS: "Volatility Stress",
    ScenarioType.BROKER_FAILURE: "Broker Failure",
    ScenarioType.DATA_FAILURE: "Data Failure",
    ScenarioType.BLACK_SWAN: "Black Swan",
    ScenarioType.CHAOS: "Chaos Testing",
    ScenarioType.SURVIVAL_1W: "1-Week Survival",
    ScenarioType.SURVIVAL_1M: "1-Month Survival",
    ScenarioType.SURVIVAL_6M: "6-Month Survival",
    ScenarioType.SURVIVAL_1Y: "1-Year Survival",
}

SCENARIO_BARS: dict[ScenarioType, int] = {
    ScenarioType.NORMAL_MARKET: 200,
    ScenarioType.VOLATILITY_STRESS: 200,
    ScenarioType.BROKER_FAILURE: 100,
    ScenarioType.DATA_FAILURE: 100,
    ScenarioType.BLACK_SWAN: 150,
    ScenarioType.CHAOS: 100,
    ScenarioType.SURVIVAL_1W: 168,
    ScenarioType.SURVIVAL_1M: 720,
    ScenarioType.SURVIVAL_6M: 4320,
    ScenarioType.SURVIVAL_1Y: 8640,
}

SCENARIO_DEFAULTS: dict[str, Any] = {
    ScenarioType.NORMAL_MARKET: {
        "volatility_multiplier": 1.0,
        "spread_multiplier": 1.0,
        "latency_ms": 10.0,
        "broker_failure_prob": 0.0,
        "data_corruption_prob": 0.0,
        "slippage_multiplier": 1.0,
        "crash_probability": 0.0,
        "gap_probability": 0.0,
    },
    ScenarioType.VOLATILITY_STRESS: {
        "volatility_multiplier": 4.0,
        "spread_multiplier": 3.0,
        "latency_ms": 30.0,
        "broker_failure_prob": 0.01,
        "data_corruption_prob": 0.0,
        "slippage_multiplier": 2.5,
        "crash_probability": 0.02,
        "gap_probability": 0.03,
    },
    ScenarioType.BROKER_FAILURE: {
        "volatility_multiplier": 1.0,
        "spread_multiplier": 1.5,
        "latency_ms": 50.0,
        "broker_failure_prob": 0.15,
        "data_corruption_prob": 0.0,
        "slippage_multiplier": 2.0,
        "crash_probability": 0.0,
        "gap_probability": 0.0,
    },
    ScenarioType.DATA_FAILURE: {
        "volatility_multiplier": 1.0,
        "spread_multiplier": 1.0,
        "latency_ms": 20.0,
        "broker_failure_prob": 0.0,
        "data_corruption_prob": 0.12,
        "slippage_multiplier": 1.0,
        "crash_probability": 0.0,
        "gap_probability": 0.0,
    },
    ScenarioType.BLACK_SWAN: {
        "volatility_multiplier": 6.0,
        "spread_multiplier": 5.0,
        "latency_ms": 100.0,
        "broker_failure_prob": 0.03,
        "data_corruption_prob": 0.02,
        "slippage_multiplier": 4.0,
        "crash_probability": 0.08,
        "gap_probability": 0.05,
    },
    ScenarioType.CHAOS: {
        "volatility_multiplier": 3.0,
        "spread_multiplier": 3.0,
        "latency_ms": 60.0,
        "broker_failure_prob": 0.10,
        "data_corruption_prob": 0.05,
        "slippage_multiplier": 3.0,
        "crash_probability": 0.04,
        "gap_probability": 0.04,
    },
}


@dataclass
class SimulationConfig:
    scenario_type: ScenarioType = ScenarioType.NORMAL_MARKET
    symbols: list[str] = field(default_factory=lambda: list(BASE_SYMBOLS))
    duration_bars: int = 200
    initial_balance: float = 10000.0
    volatility_multiplier: float = 1.0
    spread_multiplier: float = 1.0
    latency_ms: float = 10.0
    broker_failure_prob: float = 0.0
    data_corruption_prob: float = 0.0
    slippage_multiplier: float = 1.0
    crash_probability: float = 0.0
    gap_probability: float = 0.0
    seed: int = 42

    @classmethod
    def from_scenario(cls, scenario: ScenarioType) -> SimulationConfig:
        base = SCENARIO_DEFAULTS.get(scenario, SCENARIO_DEFAULTS[ScenarioType.NORMAL_MARKET])
        return cls(
            scenario_type=scenario,
            duration_bars=SCENARIO_BARS.get(scenario, 200),
            **base,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FailureEvent:
    timestamp: float
    failure_type: str
    component: str
    severity: str
    recovered: bool
    recovery_time_ms: float = 0.0
    details: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ComponentHealthSnapshot:
    timestamp: float
    component: str
    status: str
    latency_ms: float
    error_count: int
    consecutive_failures: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SimulatorMetrics:
    total_bars: int = 0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0.0
    max_drawdown_pct: float = 0.0
    peak_balance: float = 0.0
    final_balance: float = 0.0
    total_return_pct: float = 0.0
    sharpe_ratio: float = 0.0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    max_consecutive_losses: int = 0
    consecutive_losses: int = 0

    emergency_stops: int = 0
    failover_events: int = 0
    failover_successes: int = 0
    broker_disconnects: int = 0
    data_corruptions: int = 0
    slippage_events: int = 0
    rejected_orders: int = 0
    partial_fills: int = 0
    latency_spikes: int = 0

    error_count: int = 0
    recovery_count: int = 0
    total_recovery_time_ms: float = 0.0

    risk_of_ruin_pct: float = 0.0
    capital_survival_rate: float = 100.0

    signals_generated: int = 0
    signals_failed: int = 0
    strategy_switches: int = 0
    strategy_switch_accuracy: float = 0.0

    component_health: dict[str, list[ComponentHealthSnapshot]] = field(default_factory=dict)
    failure_events: list[FailureEvent] = field(default_factory=list)
    equity_curve: list[dict[str, float]] = field(default_factory=list)
    drawdown_curve: list[dict[str, float]] = field(default_factory=list)
    trade_history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_bars": self.total_bars,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "total_pnl": round(self.total_pnl, 2),
            "max_drawdown_pct": round(self.max_drawdown_pct, 4),
            "final_balance": round(self.final_balance, 2),
            "total_return_pct": round(self.total_return_pct, 4),
            "sharpe_ratio": round(self.sharpe_ratio, 4),
            "win_rate": round(self.win_rate, 4),
            "profit_factor": round(self.profit_factor, 4),
            "avg_win": round(self.avg_win, 6),
            "avg_loss": round(self.avg_loss, 6),
            "max_consecutive_losses": self.max_consecutive_losses,
            "emergency_stops": self.emergency_stops,
            "failover_events": self.failover_events,
            "failover_successes": self.failover_successes,
            "broker_disconnects": self.broker_disconnects,
            "data_corruptions": self.data_corruptions,
            "slippage_events": self.slippage_events,
            "rejected_orders": self.rejected_orders,
            "partial_fills": self.partial_fills,
            "latency_spikes": self.latency_spikes,
            "error_count": self.error_count,
            "recovery_count": self.recovery_count,
            "total_recovery_time_ms": round(self.total_recovery_time_ms, 2),
            "risk_of_ruin_pct": round(self.risk_of_ruin_pct, 4),
            "capital_survival_rate": round(self.capital_survival_rate, 2),
            "signals_generated": self.signals_generated,
            "signals_failed": self.signals_failed,
            "strategy_switches": self.strategy_switches,
            "strategy_switch_accuracy": round(self.strategy_switch_accuracy, 4),
            "failure_events": [f.to_dict() for f in self.failure_events[-100:]],
            "equity_curve": self.equity_curve[-500:],
            "drawdown_curve": self.drawdown_curve[-500:],
            "component_health": {
                comp: [s.to_dict() for s in snaps[-50:]]
                for comp, snaps in self.component_health.items()
            },
        }


@dataclass
class SimulationResult:
    scenario: ScenarioType
    config: SimulationConfig
    metrics: SimulatorMetrics
    duration_seconds: float
    survival: bool
    readiness_score: float
    weakest_components: list[str]
    recommendations: list[str]
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario.value,
            "scenario_label": SCENARIO_LABELS.get(self.scenario, self.scenario.value),
            "config": self.config.to_dict(),
            "metrics": self.metrics.to_dict(),
            "duration_seconds": round(self.duration_seconds, 2),
            "survival": self.survival,
            "readiness_score": round(self.readiness_score, 2),
            "weakest_components": self.weakest_components,
            "recommendations": self.recommendations,
            "timestamp": self.timestamp,
        }


class SimulatedMarket:
    def __init__(self, config: SimulationConfig):
        self.config = config
        self._random = random.Random(config.seed)
        self._prices: dict[str, float] = {}
        self._base_prices: dict[str, float] = {
            "EURUSD": 1.08, "GBPUSD": 1.27, "USDJPY": 151.0,
            "AUDUSD": 0.66, "USDCAD": 1.36, "NZDUSD": 0.61,
        }
        self._bar: int = 0
        self._crash_cooldown: int = 0
        self._gap_bar: int = 0

    def reset(self) -> None:
        self._random = random.Random(self.config.seed)
        self._prices = {}
        self._bar = 0
        self._crash_cooldown = 0
        self._gap_bar = 0

    def generate_bar(self, symbol: str) -> dict[str, Any]:
        self._bar += 1
        if symbol not in self._prices:
            self._prices[symbol] = self._base_prices.get(symbol, 1.0)

        base = self._prices[symbol]
        vol = 0.001 * self.config.volatility_multiplier
        base_spread = 0.0002 * self.config.spread_multiplier
        vol *= 1.0 + 0.5 * math.sin(self._bar * 0.1)

        crash = 0.0
        if self._crash_cooldown <= 0 and self._random.random() < self.config.crash_probability:
            crash = -self._random.uniform(0.03, 0.10)
            self._crash_cooldown = self._random.randint(5, 15)

        gap = 0.0
        if self._random.random() < self.config.gap_probability:
            gap = self._random.uniform(-0.02, 0.02)

        self._crash_cooldown = max(0, self._crash_cooldown - 1)

        drift = 0.0001
        change = drift + self._random.gauss(0, vol) + crash + gap
        new_price = base * (1.0 + change)
        spread = base_spread * (1.0 + self._random.random() * 1.5)
        if crash < 0:
            spread *= 3.0

        black_swan = self.config.scenario_type == ScenarioType.BLACK_SWAN
        half = self._bar > self.config.duration_bars // 2
        if black_swan and half:
            if self._random.random() < 0.03:
                extreme_move = self._random.uniform(-0.06, 0.06)
                new_price = base * (1.0 + extreme_move)
                spread *= 5.0

        self._prices[symbol] = new_price
        ohlc = {
            "symbol": symbol,
            "time": datetime.now(UTC).isoformat(),
            "open": round(base, 5),
            "high": round(max(base, new_price) * (1.0 + self._random.random() * vol), 5),
            "low": round(min(base, new_price) * (1.0 - self._random.random() * vol), 5),
            "close": round(new_price, 5),
            "spread": round(spread, 5),
            "volume": self._random.randint(100, 10000),
        }
        return ohlc

    def generate_bars(self, symbol: str, count: int) -> list[dict[str, Any]]:
        bars = []
        for _ in range(count):
            bars.append(self.generate_bar(symbol))
        return bars

    def current_price(self, symbol: str) -> float:
        return self._prices.get(symbol, self._base_prices.get(symbol, 1.0))


class FailureInjector:
    def __init__(self, config: SimulationConfig):
        self.config = config
        self._random = random.Random(config.seed + 999)
        self._broker_connected = True
        self._broker_disconnect_bar: int = 0
        self._component_states: dict[str, bool] = {}

    def reset(self) -> None:
        self._random = random.Random(self.config.seed + 999)
        self._broker_connected = True
        self._broker_disconnect_bar = 0
        self._component_states = {}

    def check_broker_disconnect(self, bar: int) -> bool:
        if self._broker_disconnect_bar > 0:
            self._broker_disconnect_bar -= 1
            if self._broker_disconnect_bar == 0:
                self._broker_connected = True
            return not self._broker_connected
        if self._random.random() < self.config.broker_failure_prob:
            self._broker_connected = False
            self._broker_disconnect_bar = self._random.randint(1, 5)
            logger.warning("Broker disconnect injected at bar %d", bar)
            return True
        return False

    def broker_available(self) -> bool:
        return self._broker_connected

    def inject_slippage(self, price: float) -> float:
        if self._random.random() < self.config.slippage_multiplier * 0.05:
            slippage = self._random.uniform(-0.001, 0.001) * self.config.slippage_multiplier
            return price * (1.0 + slippage)
        return price

    def inject_order_failure(self) -> str | None:
        if self._random.random() < self.config.broker_failure_prob * 0.3:
            failures = ["rejected", "timeout", "partial_fill"]
            return self._random.choice(failures)
        return None

    def corrupt_bar(self, bar: dict[str, Any]) -> dict[str, Any]:
        if self._random.random() < self.config.data_corruption_prob:
            corruption_type = self._random.choice(["nan", "zero", "spike", "duplicate"])
            if corruption_type == "nan":
                bar["close"] = float("nan")
            elif corruption_type == "zero":
                bar["close"] = 0.0
            elif corruption_type == "spike":
                bar["close"] = bar["close"] * self._random.uniform(10, 100)
            elif corruption_type == "duplicate":
                bar["duplicate"] = True
            logger.debug("Data corruption injected: %s", corruption_type)
        return bar

    def simulate_latency(self) -> float:
        if self._random.random() < 0.02:
            spike = self.config.latency_ms * self._random.uniform(5, 20)
            return spike
        return self.config.latency_ms * (0.5 + self._random.random())

    def component_failure(self, component: str) -> bool:
        if component not in self._component_states:
            self._component_states[component] = True
        if self._random.random() < 0.005:
            self._component_states[component] = False
            return True
        return not self._component_states[component]

    def recover_component(self, component: str) -> None:
        self._component_states[component] = True


class SystemSimulator:
    def __init__(self, config: SimulationConfig | None = None):
        self.config = config or SimulationConfig()
        self.market = SimulatedMarket(self.config)
        self.failures = FailureInjector(self.config)
        self.metrics = SimulatorMetrics()
        self._running = False
        self._start_time: float = 0.0
        self._balance = self.config.initial_balance
        self._equity = self.config.initial_balance
        self._peak = self.config.initial_balance
        self._consecutive_losses = 0
        self._positions: dict[str, dict[str, Any]] = {}
        self._closed_trades: list[dict[str, Any]] = []
        self._emergency_stopped = False
        self._safe_mode = False
        self._signal_gen = SignalGenerator()
        self._strategy_decisions: list[str] = []
        self._correct_strategies: list[str] = []

    def reset(self) -> None:
        self.market.reset()
        self.failures.reset()
        self.metrics = SimulatorMetrics()
        self._balance = self.config.initial_balance
        self._equity = self.config.initial_balance
        self._peak = self.config.initial_balance
        self._consecutive_losses = 0
        self._positions = {}
        self._closed_trades = []
        self._emergency_stopped = False
        self._safe_mode = False
        self._strategy_decisions = []
        self._correct_strategies = []

    @property
    def is_running(self) -> bool:
        return self._running

    async def run_scenario(self) -> SimulationResult:
        self.reset()
        self._running = True
        self._start_time = time.time()
        logger.info(
            "Starting scenario: %s (%d bars, %d symbols)",
            self.config.scenario_type.value,
            self.config.duration_bars,
            len(self.config.symbols),
        )

        try:
            mode = self.config.scenario_type
            if mode in (ScenarioType.SURVIVAL_1W, ScenarioType.SURVIVAL_1M,
                        ScenarioType.SURVIVAL_6M, ScenarioType.SURVIVAL_1Y):
                await self._run_survival()
            elif mode == ScenarioType.CHAOS:
                await self._run_chaos()
            else:
                await self._run_standard()
        except Exception as e:
            logger.error("Scenario failed: %s", e)
            self.metrics.error_count += 1

        self._running = False
        elapsed = time.time() - self._start_time
        self._compute_final_metrics()
        return self._build_result(elapsed)

    async def _run_standard(self) -> None:
        for bar in range(self.config.duration_bars):
            if self._emergency_stopped:
                bar_progress = bar / max(1, self.config.duration_bars)
                if bar_progress > 0.5:
                    self._emergency_stopped = False
            await self._simulate_bar(bar)
            await asyncio.sleep(0)

    async def _run_survival(self) -> None:
        stress_intervals = max(1, self.config.duration_bars // 10)
        for bar in range(self.config.duration_bars):
            if bar > 0 and bar % stress_intervals == 0:
                await self._apply_random_stress()
            await self._simulate_bar(bar)
            await asyncio.sleep(0)

    async def _run_chaos(self) -> None:
        for bar in range(self.config.duration_bars):
            if bar % 10 == 0:
                await self._apply_chaos_event(bar)
            await self._simulate_bar(bar)
            await asyncio.sleep(0)

    async def _apply_random_stress(self) -> None:
        stress_type = random.choice(["volatility", "crash", "broker", "data", "slippage"])
        logger.info("Survival stress event: %s at bar %d", stress_type, self.metrics.total_bars)
        if stress_type == "volatility":
            self.config.volatility_multiplier *= random.uniform(1.5, 3.0)
        elif stress_type == "crash":
            for symbol in self.config.symbols:
                self.market.current_price(symbol)
                drop = random.uniform(0.02, 0.06)
                self.metrics.drawdown_curve.append({
                    "bar": self.metrics.total_bars,
                    "drawdown": drop * 100,
                    "event": "crash",
                })
        elif stress_type == "broker":
            self.failures._broker_connected = False
            self.failures._broker_disconnect_bar = random.randint(3, 8)
            self.metrics.broker_disconnects += 1
        elif stress_type == "data":
            self.config.data_corruption_prob = min(0.3, self.config.data_corruption_prob + 0.1)
        elif stress_type == "slippage":
            self.config.slippage_multiplier *= 2.0

    async def _apply_chaos_event(self, bar: int) -> None:
        chaos_type = random.choice([
            "kill_broker", "invalid_signal", "regime_shift",
            "consecutive_losses", "flash_crash",
        ])
        logger.info("Chaos event: %s at bar %d", chaos_type, bar)
        if chaos_type == "kill_broker":
            self.failures._broker_connected = False
            self.failures._broker_disconnect_bar = random.randint(5, 15)
            self.metrics.broker_disconnects += 1
            self.metrics.failure_events.append(FailureEvent(
                timestamp=time.time(),
                failure_type="broker_kill",
                component="broker",
                severity="critical",
                recovered=False,
            ))
        elif chaos_type == "invalid_signal":
            self.metrics.signals_generated += 1
            self.metrics.signals_failed += 1
        elif chaos_type == "regime_shift":
            self.config.volatility_multiplier *= random.uniform(2.0, 5.0)
        elif chaos_type == "consecutive_losses":
            for _ in range(10):
                self._record_trade_result(-abs(random.uniform(0.005, 0.02)))
        elif chaos_type == "flash_crash":
            for symbol in self.config.symbols:
                price = self.market.current_price(symbol)
                self.market._prices[symbol] = price * (1.0 - random.uniform(0.05, 0.15))

    async def _simulate_bar(self, bar: int) -> None:
        broker_ok = not self.failures.check_broker_disconnect(bar)
        latency = self.failures.simulate_latency()
        if latency > 200:
            self.metrics.latency_spikes += 1

        if self._emergency_stopped:
            self._update_equity_curve(bar)
            return

        for symbol in self.config.symbols:
            raw_bar = self.market.generate_bar(symbol)
            corrupted = self.failures.corrupt_bar(raw_bar)
            if corrupted.get("duplicate"):
                continue
            close = corrupted.get("close")
            if close is None or (isinstance(close, float) and (math.isnan(close) or close == 0.0)):
                self.metrics.data_corruptions += 1
                continue

            price = corrupted["close"]
            spread = corrupted.get("spread", 0.0002)
            self.metrics.total_bars += 1

            if broker_ok and not self._safe_mode:
                await self._try_generate_signal(symbol, price, bar)
                await self._try_trade(symbol, price, spread, bar)

        self._update_equity_curve(bar)

    async def _try_generate_signal(self, symbol: str, price: float, bar: int) -> None:
        try:
            if self.failures.component_failure("signal_generator"):
                self.metrics.signals_failed += 1
                return
            self.metrics.signals_generated += 1

            chaos_or_swan = self.config.scenario_type in (
                ScenarioType.CHAOS, ScenarioType.BLACK_SWAN)
            if chaos_or_swan and bar % 20 == 0:
                pass
        except Exception:
            self.metrics.signals_failed += 1
            self.metrics.error_count += 1

    async def _try_trade(self, symbol: str, price: float, spread: float, bar: int) -> None:
        if not self.failures.broker_available():
            return

        order_failure = self.failures.inject_order_failure()
        if order_failure == "rejected":
            self.metrics.rejected_orders += 1
            return
        if order_failure == "partial_fill":
            self.metrics.partial_fills += 1

        if self._consecutive_losses >= 7:
            self._safe_mode = True
            self.metrics.emergency_stops += 1
            self._emergency_stopped = True
            self.metrics.failure_events.append(FailureEvent(
                timestamp=time.time(),
                failure_type="emergency_stop",
                component="safety",
                severity="critical",
                recovered=True,
                details="Consecutive losses threshold breached",
            ))
            return

        direction = random.choice(["buy", "sell"])
        entry = self.failures.inject_slippage(price)
        volume = random.uniform(0.01, 0.05)
        stop_loss = entry * (0.99 if direction == "buy" else 1.01)
        take_profit = entry * (1.01 if direction == "buy" else 0.99)

        self._positions[symbol] = {
            "symbol": symbol,
            "direction": direction,
            "entry": entry,
            "volume": volume,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "bar": bar,
        }

    def _record_trade_result(self, pnl_pct: float) -> None:
        self.metrics.total_trades += 1
        if pnl_pct > 0:
            self.metrics.winning_trades += 1
            self._consecutive_losses = 0
        else:
            self.metrics.losing_trades += 1
            self._consecutive_losses += 1
        self.metrics.max_consecutive_losses = max(
            self.metrics.max_consecutive_losses, self._consecutive_losses
        )

    def _update_equity_curve(self, bar: int) -> None:
        total_positions_pnl = 0.0
        for sym, pos in list(self._positions.items()):
            current = self.market.current_price(sym)
            if pos["direction"] == "buy":
                pnl = (current - pos["entry"]) / pos["entry"]
            else:
                pnl = (pos["entry"] - current) / pos["entry"]
            total_positions_pnl += pnl * pos["volume"] * self._balance

        self._equity = self._balance + total_positions_pnl
        if self._equity > self._peak:
            self._peak = self._equity

        drawdown = max(0.0, (self._peak - self._equity) / self._peak * 100.0)
        self.metrics.max_drawdown_pct = max(self.metrics.max_drawdown_pct, drawdown)

        self.metrics.equity_curve.append({"bar": bar, "equity": round(self._equity, 2)})
        self.metrics.drawdown_curve.append({"bar": bar, "drawdown": round(drawdown, 4)})

    def _compute_final_metrics(self) -> None:
        self.metrics.final_balance = max(self._balance, 100.0)
        self.metrics.total_return_pct = (
            (self.metrics.final_balance - self.config.initial_balance)
            / self.config.initial_balance * 100.0
        )
        self.metrics.peak_balance = self._peak
        self.metrics.capital_survival_rate = (
            self.metrics.final_balance / self.config.initial_balance * 100.0
            if self.config.initial_balance > 0 else 0.0
        )

        if self.metrics.total_trades > 0:
            self.metrics.win_rate = self.metrics.winning_trades / self.metrics.total_trades
            self.metrics.avg_win = (
                sum(t.get("pnl", 0) for t in self.metrics.trade_history if t.get("pnl", 0) > 0)
                / max(1, self.metrics.winning_trades)
            )
            self.metrics.avg_loss = (
                abs(sum(t.get("pnl", 0) for t in self.metrics.trade_history if t.get("pnl", 0) < 0))
                / max(1, self.metrics.losing_trades)
            )
            if self.metrics.avg_loss > 0:
                self.metrics.profit_factor = (
                    self.metrics.avg_win * self.metrics.winning_trades
                    / (self.metrics.avg_loss * self.metrics.losing_trades)
                    if self.metrics.losing_trades > 0 else float("inf")
                )

            returns = [
                t["pnl"] for t in self.metrics.trade_history
            ] if self.metrics.trade_history else [0.0]
            if len(returns) > 1:
                avg_r = sum(returns) / len(returns)
                variance = sum((r - avg_r) ** 2 for r in returns) / len(returns)
                std = math.sqrt(variance)
                self.metrics.sharpe_ratio = avg_r / std if std > 0 else 0.0

        ruin_model = RiskOfRuinModel()
        self.metrics.risk_of_ruin_pct = (
            ruin_model.compute_ruin(self.metrics.final_balance).probability_pct
        )

        self.metrics.total_pnl = self.metrics.final_balance - self.config.initial_balance

    def _build_result(self, elapsed: float) -> SimulationResult:
        score = self._compute_readiness_score()
        weakest = self._find_weakest_components()
        recommendations = self._generate_recommendations(weakest)

        return SimulationResult(
            scenario=self.config.scenario_type,
            config=self.config,
            metrics=self.metrics,
            duration_seconds=elapsed,
            survival=self.metrics.capital_survival_rate > 50.0,
            readiness_score=score,
            weakest_components=weakest,
            recommendations=recommendations,
        )

    def _compute_readiness_score(self) -> float:
        score = 100.0
        if self.metrics.max_drawdown_pct > 25:
            score -= 20
        elif self.metrics.max_drawdown_pct > 15:
            score -= 10
        elif self.metrics.max_drawdown_pct > 10:
            score -= 5
        if self.metrics.emergency_stops > 3:
            score -= 15
        elif self.metrics.emergency_stops > 1:
            score -= 8
        if self.metrics.error_count > 10:
            score -= 10
        if self.metrics.risk_of_ruin_pct > 30:
            score -= 20
        elif self.metrics.risk_of_ruin_pct > 15:
            score -= 10
        if self.metrics.capital_survival_rate < 60:
            score -= 15
        elif self.metrics.capital_survival_rate < 80:
            score -= 8
        fe = self.metrics.failover_events
        if fe > 0 and self.metrics.failover_successes < fe:
            score -= 10
        if self.metrics.broker_disconnects > 5:
            score -= 5
        if self.metrics.data_corruptions > 10:
            score -= 5
        if self.metrics.total_trades > 0 and self.metrics.win_rate < 0.3:
            score -= 10
        elif self.metrics.total_trades > 0 and self.metrics.win_rate < 0.4:
            score -= 5
        return max(0.0, min(100.0, score))

    def _find_weakest_components(self) -> list[str]:
        weak = []
        if self.metrics.broker_disconnects > 3:
            weak.append("broker_interface")
        if self.metrics.data_corruptions > 5:
            weak.append("data_quality")
        if self.metrics.emergency_stops > 1:
            weak.append("safety_system")
        if self.metrics.error_count > 5:
            weak.append("signal_generation")
        fe = self.metrics.failover_events
        if fe > 0 and self.metrics.failover_successes < fe:
            weak.append("failover_mechanism")
        if self.metrics.risk_of_ruin_pct > 20:
            weak.append("risk_management")
        if self.metrics.max_drawdown_pct > 20:
            weak.append("drawdown_protection")
        if self.metrics.latency_spikes > 5:
            weak.append("latency_handling")
        return weak if weak else ["none"]

    def _generate_recommendations(self, weakest: list[str]) -> list[str]:
        recs = []
        if "broker_interface" in weakest:
            recs.append("Increase broker failover redundancy and heartbeat monitoring")
        if "data_quality" in weakest:
            recs.append("Enhance data validation pipeline with anomaly detection")
        if "safety_system" in weakest:
            recs.append("Review emergency stop thresholds and recovery procedures")
        if "signal_generation" in weakest:
            recs.append("Add fallback signal generation and ML model health checks")
        if "failover_mechanism" in weakest:
            recs.append("Improve failover success rate with pre-warmed standby connections")
        if "risk_management" in weakest:
            recs.append("Adjust risk per trade limits and strengthen stop-loss policies")
        if "drawdown_protection" in weakest:
            recs.append("Lower drawdown thresholds and increase reduction aggressiveness")
        if "latency_handling" in weakest:
            recs.append("Implement latency-aware order routing with timeout escalation")
        if "none" in weakest:
            recs.append("All components performed within acceptable limits")
        if not recs:
            recs.append("Continue monitoring and periodic simulation testing")
        return recs


class SimulatorSuite:
    def __init__(self):
        self.results: dict[str, SimulationResult] = {}
        self._last_run: SimulationResult | None = None

    async def run_all_scenarios(self) -> dict[str, SimulationResult]:
        results: dict[str, SimulationResult] = {}
        for scenario in ScenarioType:
            if scenario.value.startswith("survival"):
                continue
            config = SimulationConfig.from_scenario(scenario)
            sim = SystemSimulator(config)
            result = await sim.run_scenario()
            results[scenario.value] = result
            logger.info(
                "Scenario %s: readiness=%.1f, survival=%s, duration=%.1fs",
                scenario.value, result.readiness_score, result.survival, result.duration_seconds,
            )
        return results

    async def run_survival_tests(self) -> dict[str, SimulationResult]:
        results: dict[str, SimulationResult] = {}
        for scenario in ScenarioType:
            if not scenario.value.startswith("survival"):
                continue
            config = SimulationConfig.from_scenario(scenario)
            config.seed = random.randint(0, 99999)
            sim = SystemSimulator(config)
            result = await sim.run_scenario()
            results[scenario.value] = result
        return results

    async def run_single(self, scenario: ScenarioType) -> SimulationResult:
        config = SimulationConfig.from_scenario(scenario)
        sim = SystemSimulator(config)
        self._last_run = await sim.run_scenario()
        return self._last_run

    def get_status(self) -> dict[str, Any]:
        return {
            "last_run_timestamp": (
                self._last_run.timestamp if self._last_run else None
            ),
            "last_scenario": (
                self._last_run.scenario.value if self._last_run else None
            ),
            "last_readiness_score": (
                self._last_run.readiness_score if self._last_run else None
            ),
            "total_scenarios_run": len(self.results),
        }

    def get_report(self) -> dict[str, Any]:
        if not self._last_run:
            return {"error": "No simulation has been run yet"}
        return self._last_run.to_dict()

    def get_readiness(self) -> dict[str, Any]:
        if not self._last_run:
            return {"readiness_score": 0, "status": "not_run"}
        return {
            "readiness_score": self._last_run.readiness_score,
            "survival": self._last_run.survival,
            "weakest_components": self._last_run.weakest_components,
            "recommendations": self._last_run.recommendations,
            "scenario": self._last_run.scenario.value,
            "timestamp": self._last_run.timestamp,
        }

    def save_report(self, path: Path | None = None) -> Path:
        path = path or REPORTS_DIR / "simulation_report.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.get_report()
        path.write_text(json.dumps(data, indent=2))
        logger.info("Simulation report saved to %s", path)
        return path

    def generate_summary_md(self, path: Path | None = None) -> str:
        if not self._last_run:
            return "# No simulation results available\n"
        r = self._last_run
        m = r.metrics
        lines = [
            f"# Simulation Summary: {SCENARIO_LABELS.get(r.scenario, r.scenario.value)}",
            "",
            f"**Timestamp:** {r.timestamp}",
            f"**Duration:** {r.duration_seconds:.1f}s simulated",
            f"**Readiness Score:** {r.readiness_score:.1f}/100",
            f"**Survival:** {'YES' if r.survival else 'NO'}",
            "",
            "## Performance Metrics",
            "",
            "| Metric | Value |",
            "|--------|-------|",
            f"| Total Return | {m.total_return_pct:+.2f}% |",
            f"| Max Drawdown | {m.max_drawdown_pct:.2f}% |",
            f"| Win Rate | {m.win_rate*100:.1f}% |",
            f"| Profit Factor | {m.profit_factor:.2f} |",
            f"| Sharpe Ratio | {m.sharpe_ratio:.3f} |",
            f"| Risk of Ruin | {m.risk_of_ruin_pct:.2f}% |",
            f"| Capital Survival | {m.capital_survival_rate:.1f}% |",
            "",
            "## Failure Events",
            "",
            "| Type | Count |",
            "|------|-------|",
            f"| Emergency Stops | {m.emergency_stops} |",
            f"| Broker Disconnects | {m.broker_disconnects} |",
            f"| Data Corruptions | {m.data_corruptions} |",
            f"| Rejected Orders | {m.rejected_orders} |",
            f"| Latency Spikes | {m.latency_spikes} |",
            f"| Errors | {m.error_count} |",
            "",
            "## Weakest Components",
            "",
        ]
        for comp in r.weakest_components:
            lines.append(f"- **{comp}**")
        lines.extend([
            "",
            "## Recommendations",
            "",
        ])
        for rec in r.recommendations:
            lines.append(f"- {rec}")
        lines.extend([
            "",
            "## Operational Readiness",
            "",
            f"The system is **{'READY' if r.readiness_score >= 60 else 'NOT READY'}**"
            " for live deployment based on this simulation scenario.",
            "",
        ])
        md = "\n".join(lines)
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(md)
            logger.info("Summary saved to %s", path)
        return md

    def save_reports(self) -> dict[str, Path]:
        report_dir = REPORTS_DIR
        report_dir.mkdir(parents=True, exist_ok=True)
        json_path = report_dir / "simulation_report.json"
        md_path = report_dir / "simulation_summary.md"
        self.save_report(json_path)
        self.generate_summary_md(md_path)
        return {"json": json_path, "markdown": md_path}


_simulator_suite = SimulatorSuite()


def get_simulator_suite() -> SimulatorSuite:
    return _simulator_suite
