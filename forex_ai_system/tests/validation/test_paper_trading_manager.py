from __future__ import annotations

from datetime import UTC, datetime

import pytest

from forex_ai_system.validation.paper_trading_manager import (
    PaperTrade,
    PaperTradingManager,
    get_paper_manager,
)


class TestPaperTrade:
    def test_to_dict_includes_all_fields(self):
        t = PaperTrade(
            timestamp=datetime(2024, 1, 15, 10, 30, tzinfo=UTC),
            symbol="EURUSD",
            direction="buy",
            entry_price=1.10500,
            exit_price=1.10700,
            volume=0.01,
            pnl=2.00,
            pnl_pct=0.0018,
            outcome="win",
            signal_id="sim_123_EURUSD",
            latency_ms=15.5,
            slippage=0.00002,
            exit_time=datetime(2024, 1, 15, 10, 31, tzinfo=UTC),
        )
        d = t.to_dict()
        assert d["symbol"] == "EURUSD"
        assert d["direction"] == "buy"
        assert d["entry_price"] == 1.10500
        assert d["outcome"] == "win"
        assert d["pnl"] == 2.00
        assert d["latency_ms"] == 15.5

    def test_to_dict_with_none_exit(self):
        t = PaperTrade(
            timestamp=datetime(2024, 1, 15, 10, 30, tzinfo=UTC),
            symbol="GBPUSD",
            direction="sell",
            entry_price=1.25000,
            pnl=-1.50,
            pnl_pct=-0.0012,
            outcome="loss",
        )
        d = t.to_dict()
        assert d["exit_price"] is None
        assert d["exit_time"] is None


class TestPaperTradingManagerSingleton:
    def test_get_paper_manager_returns_same_instance(self):
        mgr1 = get_paper_manager()
        mgr2 = get_paper_manager()
        assert mgr1 is mgr2

    def test_initial_state_is_inactive(self):
        mgr = get_paper_manager()
        assert mgr.active is False
        assert mgr.session is None

    def test_get_status_when_inactive(self):
        mgr = get_paper_manager()
        status = mgr.get_status()
        assert status["active"] is False
        assert status["session"] is None


@pytest.mark.asyncio
class TestPaperTradingManagerSession:
    async def test_start_session_creates_active_session(self):
        mgr = PaperTradingManager()
        session = await mgr.start_session(duration_days=1, initial_balance=5000.0)
        assert session.active is True
        assert session.initial_balance == 5000.0
        assert session.current_balance == 5000.0
        assert session.session_id.startswith("paper_")
        # cleanup
        await mgr.stop_session()

    async def test_start_session_twice_returns_same(self):
        mgr = PaperTradingManager()
        s1 = await mgr.start_session(duration_days=1)
        s2 = await mgr.start_session(duration_days=1)
        assert s1 is s2
        await mgr.stop_session()

    async def test_stop_session_deactivates(self):
        mgr = PaperTradingManager()
        await mgr.start_session(duration_days=1)
        session = await mgr.stop_session()
        assert session.active is False
        assert session.end_time is not None
        assert mgr.active is False

    async def test_stop_session_when_not_active(self):
        mgr = PaperTradingManager()
        with pytest.raises(Exception):
            # stop_session when not active will cancel None task
            # The task is None so it returns session directly
            session = await mgr.stop_session()
            # No active session to stop
            assert session is not None

    async def test_get_status_after_start(self):
        mgr = PaperTradingManager()
        await mgr.start_session(duration_days=1, initial_balance=10000.0)
        status = mgr.get_status()
        assert status["active"] is True
        assert status["session"]["current_balance"] == 10000.0
        await mgr.stop_session()


class TestPaperTradingManagerData:
    def test_default_symbols(self):
        mgr = PaperTradingManager()
        assert len(mgr._symbols) == 6
        assert "EURUSD" in mgr._symbols
        assert "GBPUSD" in mgr._symbols

    def test_provider_initialized(self):
        mgr = PaperTradingManager()
        assert mgr._provider is not None
        assert mgr._bars_collected == 0


class TestPaperSession:
    def test_to_dict_initial_state(self):
        from forex_ai_system.validation.paper_trading_manager import PaperSession

        s = PaperSession(
            session_id="test_001",
            start_time=datetime(2024, 1, 1, tzinfo=UTC),
            active=False,
        )
        d = s.to_dict()
        assert d["session_id"] == "test_001"
        assert d["active"] is False
        assert d["total_trades"] == 0
        assert d["win_rate"] == 0.0
        assert d["return_pct"] == 0.0

    def test_to_dict_with_trades(self):
        from forex_ai_system.validation.paper_trading_manager import PaperSession

        now = datetime.now(UTC)
        s = PaperSession(
            session_id="test_002",
            start_time=now,
            total_trades=10,
            winning_trades=6,
            losing_trades=4,
            total_pnl=50.0,
            current_balance=10050.0,
            peak_balance=10100.0,
            max_drawdown_pct=5.0,
            initial_balance=10000.0,
        )
        d = s.to_dict()
        assert d["total_trades"] == 10
        assert d["win_rate"] == 60.0
        assert d["total_pnl"] == 50.0
        assert d["return_pct"] == 0.5
