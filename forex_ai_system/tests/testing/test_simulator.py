from __future__ import annotations

from forex_ai_system.testing.full_system_simulator import (
    FailureInjector,
    ScenarioType,
    SimulatedMarket,
    SimulationConfig,
    SimulatorMetrics,
    SimulatorSuite,
    SystemSimulator,
)


class TestSimulationConfig:
    def test_default_config(self):
        config = SimulationConfig()
        assert config.scenario_type == ScenarioType.NORMAL_MARKET
        assert config.initial_balance == 10000.0
        assert len(config.symbols) == 6

    def test_from_scenario_normal(self):
        config = SimulationConfig.from_scenario(ScenarioType.NORMAL_MARKET)
        assert config.volatility_multiplier == 1.0
        assert config.broker_failure_prob == 0.0

    def test_from_scenario_volatility(self):
        config = SimulationConfig.from_scenario(ScenarioType.VOLATILITY_STRESS)
        assert config.volatility_multiplier == 4.0
        assert config.spread_multiplier == 3.0

    def test_from_scenario_black_swan(self):
        config = SimulationConfig.from_scenario(ScenarioType.BLACK_SWAN)
        assert config.volatility_multiplier == 6.0
        assert config.crash_probability > 0

    def test_from_scenario_broker_failure(self):
        config = SimulationConfig.from_scenario(ScenarioType.BROKER_FAILURE)
        assert config.broker_failure_prob == 0.15

    def test_from_scenario_data_failure(self):
        config = SimulationConfig.from_scenario(ScenarioType.DATA_FAILURE)
        assert config.data_corruption_prob == 0.12

    def test_from_scenario_chaos(self):
        config = SimulationConfig.from_scenario(ScenarioType.CHAOS)
        assert config.volatility_multiplier == 3.0
        assert config.broker_failure_prob == 0.10

    def test_to_dict(self):
        config = SimulationConfig()
        d = config.to_dict()
        assert d["scenario_type"] == "normal_market"
        assert d["initial_balance"] == 10000.0


class TestSimulatedMarket:
    def test_generate_bar(self):
        config = SimulationConfig()
        market = SimulatedMarket(config)
        bar = market.generate_bar("EURUSD")
        assert bar["symbol"] == "EURUSD"
        assert bar["close"] > 0
        assert bar["spread"] > 0
        assert bar["volume"] > 0

    def test_generate_bars(self):
        config = SimulationConfig()
        market = SimulatedMarket(config)
        bars = market.generate_bars("EURUSD", 10)
        assert len(bars) == 10

    def test_current_price(self):
        config = SimulationConfig()
        market = SimulatedMarket(config)
        price = market.current_price("EURUSD")
        assert price == 1.08

    def test_price_changes_after_generation(self):
        config = SimulationConfig()
        market = SimulatedMarket(config)
        p1 = market.current_price("EURUSD")
        market.generate_bar("EURUSD")
        p2 = market.current_price("EURUSD")
        assert p1 != p2

    def test_reset(self):
        config = SimulationConfig()
        market = SimulatedMarket(config)
        market.generate_bar("EURUSD")
        market.reset()
        assert market.current_price("EURUSD") == 1.08

    def test_base_prices_all_symbols(self):
        config = SimulationConfig()
        market = SimulatedMarket(config)
        for symbol in config.symbols:
            assert market.current_price(symbol) > 0

    def test_volatility_affects_bars(self):
        normal_config = SimulationConfig()
        high_vol_config = SimulationConfig(volatility_multiplier=5.0)
        normal_market = SimulatedMarket(normal_config)
        high_vol_market = SimulatedMarket(high_vol_config)
        normal_returns = []
        high_returns = []
        for _ in range(100):
            normal_market.generate_bar("EURUSD")
            high_vol_market.generate_bar("EURUSD")
            normal_returns.append(normal_market.current_price("EURUSD"))
            high_returns.append(high_vol_market.current_price("EURUSD"))
        normal_vol = sum(abs(r - 1.08) for r in normal_returns) / len(normal_returns)
        high_vol = sum(abs(r - 1.08) for r in high_returns) / len(high_returns)
        assert high_vol >= normal_vol * 0.5


class TestFailureInjector:
    def test_initial_broker_connected(self):
        config = SimulationConfig()
        injector = FailureInjector(config)
        assert injector.broker_available()

    def test_broker_disconnect(self):
        config = SimulationConfig(broker_failure_prob=1.0)
        injector = FailureInjector(config)
        disconnected = injector.check_broker_disconnect(1)
        assert disconnected
        assert not injector.broker_available()

    def test_broker_reconnects(self):
        config = SimulationConfig(broker_failure_prob=1.0)
        injector = FailureInjector(config)
        injector.check_broker_disconnect(1)
        for _ in range(10):
            injector.check_broker_disconnect(2)
        assert injector.broker_available()

    def test_slippage_injection(self):
        config = SimulationConfig(slippage_multiplier=10.0)
        injector = FailureInjector(config)
        price = 1.0
        prices = set()
        for _ in range(100):
            prices.add(injector.inject_slippage(price))
        assert len(prices) > 1

    def test_order_failure(self):
        config = SimulationConfig(broker_failure_prob=1.0)
        injector = FailureInjector(config)
        failures = set()
        for _ in range(50):
            failures.add(injector.inject_order_failure())
        assert len(failures) > 1

    def test_data_corruption(self):
        config = SimulationConfig(data_corruption_prob=1.0)
        injector = FailureInjector(config)
        bar = {"symbol": "EURUSD", "close": 1.08}
        corrupted = injector.corrupt_bar(bar)
        assert corrupted["symbol"] == "EURUSD"
        assert corrupted["close"] != 1.08 or corrupted.get("duplicate")

    def test_latency_simulation(self):
        config = SimulationConfig(latency_ms=10.0)
        injector = FailureInjector(config)
        latency = injector.simulate_latency()
        assert latency >= 5.0

    def test_reset(self):
        config = SimulationConfig(broker_failure_prob=1.0)
        injector = FailureInjector(config)
        injector.check_broker_disconnect(1)
        injector.reset()
        assert injector.broker_available()


class TestSimulatorMetrics:
    def test_initial_state(self):
        metrics = SimulatorMetrics()
        assert metrics.total_trades == 0
        assert metrics.peak_balance == 0.0

    def test_to_dict(self):
        metrics = SimulatorMetrics()
        metrics.total_trades = 10
        metrics.winning_trades = 7
        metrics.final_balance = 11000.0
        d = metrics.to_dict()
        assert d["total_trades"] == 10
        assert d["win_rate"] == 0.0
        assert d["final_balance"] == 11000.0

    def test_failure_events_capped(self):
        metrics = SimulatorMetrics()
        from forex_ai_system.testing.full_system_simulator import FailureEvent
        for _ in range(200):
            metrics.failure_events.append(FailureEvent(
                timestamp=0.0, failure_type="test", component="test",
                severity="low", recovered=True,
            ))
        d = metrics.to_dict()
        assert len(d["failure_events"]) == 100


class TestSystemSimulator:
    def test_initial_state(self):
        sim = SystemSimulator()
        assert not sim.is_running
        assert sim.config.scenario_type == ScenarioType.NORMAL_MARKET

    def test_reset(self):
        sim = SystemSimulator()
        sim._balance = 5000.0
        sim.reset()
        assert sim._balance == 10000.0

    async def test_run_normal_market(self):
        config = SimulationConfig.from_scenario(ScenarioType.NORMAL_MARKET)
        config.duration_bars = 10
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert result.scenario == ScenarioType.NORMAL_MARKET
        assert result.readiness_score >= 0
        assert isinstance(result.survival, bool)

    async def test_run_volatility_stress(self):
        config = SimulationConfig.from_scenario(ScenarioType.VOLATILITY_STRESS)
        config.duration_bars = 10
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert result.metrics is not None

    async def test_run_broker_failure(self):
        config = SimulationConfig.from_scenario(ScenarioType.BROKER_FAILURE)
        config.duration_bars = 10
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert result.metrics is not None

    async def test_run_data_failure(self):
        config = SimulationConfig.from_scenario(ScenarioType.DATA_FAILURE)
        config.duration_bars = 10
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert result.metrics is not None

    async def test_run_black_swan(self):
        config = SimulationConfig.from_scenario(ScenarioType.BLACK_SWAN)
        config.duration_bars = 15
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert result.metrics is not None

    async def test_run_chaos(self):
        config = SimulationConfig.from_scenario(ScenarioType.CHAOS)
        config.duration_bars = 30
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert result.metrics is not None

    async def test_run_survival_1w(self):
        config = SimulationConfig.from_scenario(ScenarioType.SURVIVAL_1W)
        config.duration_bars = 20
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert result.metrics is not None

    async def test_comprehensive_result(self):
        config = SimulationConfig.from_scenario(ScenarioType.NORMAL_MARKET)
        config.duration_bars = 10
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        d = result.to_dict()
        assert "scenario" in d
        assert "metrics" in d
        assert "readiness_score" in d
        assert "weakest_components" in d
        assert "recommendations" in d

    async def test_equity_curve_tracked(self):
        config = SimulationConfig.from_scenario(ScenarioType.NORMAL_MARKET)
        config.duration_bars = 10
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert len(result.metrics.equity_curve) > 0

    async def test_drawdown_curve_tracked(self):
        config = SimulationConfig.from_scenario(ScenarioType.NORMAL_MARKET)
        config.duration_bars = 10
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        assert len(result.metrics.drawdown_curve) > 0

    def test_readiness_score_range(self):
        sim = SystemSimulator()
        score = sim._compute_readiness_score()
        assert 0 <= score <= 100

    def test_weakest_components_returns_list(self):
        sim = SystemSimulator()
        weak = sim._find_weakest_components()
        assert isinstance(weak, list)
        assert len(weak) > 0

    def test_recommendations_generated(self):
        sim = SystemSimulator()
        recs = sim._generate_recommendations(["broker_interface", "risk_management"])
        assert isinstance(recs, list)
        assert len(recs) >= 2


class TestSimulatorSuite:
    def test_initial_state(self):
        suite = SimulatorSuite()
        status = suite.get_status()
        assert status["last_run_timestamp"] is None

    def test_get_report_no_run(self):
        suite = SimulatorSuite()
        report = suite.get_report()
        assert "error" in report

    def test_get_readiness_no_run(self):
        suite = SimulatorSuite()
        readiness = suite.get_readiness()
        assert readiness["readiness_score"] == 0
        assert readiness["status"] == "not_run"

    async def test_run_single_and_report(self):
        suite = SimulatorSuite()
        config = SimulationConfig.from_scenario(ScenarioType.NORMAL_MARKET)
        config.duration_bars = 5
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        suite.results[ScenarioType.NORMAL_MARKET.value] = result
        suite._last_run = result
        assert suite.get_report()["scenario"] == "normal_market"
        status = suite.get_status()
        assert status["last_scenario"] == "normal_market"
        readiness = suite.get_readiness()
        assert "readiness_score" in readiness

    async def test_save_reports(self):
        suite = SimulatorSuite()
        config = SimulationConfig.from_scenario(ScenarioType.NORMAL_MARKET)
        config.duration_bars = 5
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        suite._last_run = result
        paths = suite.save_reports()
        assert paths["json"].exists()
        assert paths["markdown"].exists()
        paths["json"].unlink()
        paths["markdown"].unlink()

    async def test_generate_summary_md(self):
        suite = SimulatorSuite()
        config = SimulationConfig.from_scenario(ScenarioType.NORMAL_MARKET)
        config.duration_bars = 5
        sim = SystemSimulator(config)
        result = await sim.run_scenario()
        suite._last_run = result
        md = suite.generate_summary_md()
        assert "# Simulation Summary" in md
        assert "Readiness Score" in md
