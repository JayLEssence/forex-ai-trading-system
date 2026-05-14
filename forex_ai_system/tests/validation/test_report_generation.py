from __future__ import annotations

import pytest

from forex_ai_system.validation.paper_trading_manager import (
    PaperTradingManager,
)
from forex_ai_system.validation.reporter import DailyValidationReporter


class TestDailyValidationReporter:
    def test_reporter_initialization(self):
        reporter = DailyValidationReporter()
        assert reporter._scorer is not None
        assert reporter._go_no_go is not None
        assert reporter._paper is None

    def test_reporter_with_paper_manager(self):
        mgr = PaperTradingManager()
        reporter = DailyValidationReporter(paper_manager=mgr)
        assert reporter._paper is mgr

    def test_estimate_ruin(self):
        reporter = DailyValidationReporter()
        assert reporter._estimate_ruin(5000, 10000) == 75.0
        assert reporter._estimate_ruin(9000, 10000) == 5.0
        assert reporter._estimate_ruin(12000, 10000) == 0.0
        assert reporter._estimate_ruin(0, 10000) == 100.0

    def test_recommend_action_go(self):
        from forex_ai_system.validation.go_no_go import GoNoGoDecision
        reporter = DailyValidationReporter()
        action = reporter._recommend_action(GoNoGoDecision.GO, 90, 5, 60)
        assert "Proceed" in action

    def test_recommend_action_no_go(self):
        from forex_ai_system.validation.go_no_go import GoNoGoDecision
        reporter = DailyValidationReporter()
        action = reporter._recommend_action(GoNoGoDecision.NO_GO, 40, 25, 30)
        assert "Do not trade" in action

    def test_recommend_action_hold(self):
        from forex_ai_system.validation.go_no_go import GoNoGoDecision
        reporter = DailyValidationReporter()
        action = reporter._recommend_action(GoNoGoDecision.HOLD, 65, 18, 45)
        assert "Hold" in action

    def test_recommend_action_hold_continue_monitoring(self):
        from forex_ai_system.validation.go_no_go import GoNoGoDecision
        reporter = DailyValidationReporter()
        action = reporter._recommend_action(GoNoGoDecision.HOLD, 75, 10, 55)
        assert "Continue monitoring" in action

    def test_get_session_data_no_manager(self):
        reporter = DailyValidationReporter()
        data = reporter._get_session_data()
        assert data == {}

    def test_get_session_data_with_manager(self):
        mgr = PaperTradingManager()
        reporter = DailyValidationReporter(paper_manager=mgr)
        data = reporter._get_session_data()
        assert data == {}

    def test_compute_failure_reasons_empty(self):
        reporter = DailyValidationReporter()
        reasons = reporter._compute_failure_reasons([])
        assert reasons == {"none": 0}

    def test_compute_failure_reasons_high_slippage(self):
        reporter = DailyValidationReporter()
        trades = [
            {"outcome": "loss", "slippage": 0.005, "latency_ms": 50,
             "direction": "buy", "pnl": -10},
        ]
        reasons = reporter._compute_failure_reasons(trades)
        assert "high_slippage" in reasons

    def test_compute_failure_reasons_high_latency(self):
        reporter = DailyValidationReporter()
        trades = [
            {"outcome": "loss", "slippage": 0.0001, "latency_ms": 500,
             "direction": "buy", "pnl": -10},
        ]
        reasons = reporter._compute_failure_reasons(trades)
        assert "high_latency" in reasons

    def test_compute_failure_reasons_wrong_direction(self):
        reporter = DailyValidationReporter()
        trades = [
            {"outcome": "loss", "slippage": 0.0001, "latency_ms": 50,
             "direction": "sell", "pnl": -10},
        ]
        reasons = reporter._compute_failure_reasons(trades)
        assert "wrong_direction" in reasons

    def test_compute_strategy_performance(self):
        reporter = DailyValidationReporter()
        trades = [
            {"signal_id": "sim_123_EURUSD", "pnl": 10},
            {"signal_id": "sim_456_GBPUSD", "pnl": -5},
            {"signal_id": "sim_789_USDJPY", "pnl": 15},
        ]
        perf = reporter._compute_strategy_performance(trades)
        assert "sim" in perf
        assert perf["sim"]["trades"] == 3

    def test_compute_session_performance(self):
        reporter = DailyValidationReporter()
        trades = [
            {"timestamp": "2024-01-15T10:30:00", "pnl": 10},
            {"timestamp": "2024-01-15T14:30:00", "pnl": -5},
            {"timestamp": "2024-01-15T20:00:00", "pnl": 15},
        ]
        perf = reporter._compute_session_performance(trades)
        assert "london_open" in perf
        assert "london_ny_overlap" in perf
        assert "ny" in perf

    def test_compute_regime_performance(self):
        reporter = DailyValidationReporter()
        trades = [
            {"regime": "trending", "pnl": 10},
            {"regime": "ranging", "pnl": -5},
            {"regime": "trending", "pnl": 15},
        ]
        perf = reporter._compute_regime_performance(trades)
        assert perf["trending"]["trades"] == 2

    @pytest.mark.asyncio
    async def test_generate_for_date_no_session(self):
        reporter = DailyValidationReporter()
        report = await reporter.generate_for_date("2024-01-15")
        assert report["date"] == "2024-01-15"
        assert report["summary"]["total_trades"] == 0

    @pytest.mark.asyncio
    async def test_generate_today_creates_report(self):
        reporter = DailyValidationReporter()
        report = await reporter.generate_today()
        assert "date" in report
        assert "summary" in report
        assert "readiness" in report
        assert "recommended_action" in report

    def test_render_markdown_contains_sections(self):
        reporter = DailyValidationReporter()
        report = {
            "date": "2024-01-15",
            "generated_at": "2024-01-15T12:00:00",
            "summary": {
                "total_trades": 10, "winning_trades": 6, "losing_trades": 4,
                "win_rate_pct": 60.0, "total_pnl": 50.0, "avg_win": 15.0,
                "avg_loss": -5.0, "max_drawdown_pct": 5.0,
                "total_return_pct": 0.5, "current_balance": 10050.0,
            },
            "strategy_performance": {},
            "session_performance": {},
            "regime_performance": {},
            "top_failure_reasons": [],
            "readiness": {
                "score": 85.0, "decision": "GO", "reasons": ["Ready"],
            },
            "recommended_action": "Proceed with paper trading.",
        }
        md = reporter._render_markdown(report)
        assert "Daily Validation Report" in md
        assert "Readiness Score" in md
        assert "GO" in md
        assert "Proceed with paper trading" in md

    def test_save_creates_files(self, tmp_path):
        # Temporarily override REPORTS_DIR
        import forex_ai_system.validation.reporter as mod
        original = mod.REPORTS_DIR
        mod.REPORTS_DIR = tmp_path / "daily"

        reporter = DailyValidationReporter()
        report = {
            "date": "2024-01-15",
            "generated_at": "2024-01-15T12:00:00",
            "summary": {
                "total_trades": 0, "winning_trades": 0, "losing_trades": 0,
                "win_rate_pct": 0.0, "total_pnl": 0.0, "avg_win": 0.0,
                "avg_loss": 0.0, "max_drawdown_pct": 0.0,
                "total_return_pct": 0.0, "current_balance": 10000.0,
            },
            "strategy_performance": {},
            "session_performance": {},
            "regime_performance": {},
            "top_failure_reasons": [],
            "readiness": {
                "score": 0.0, "decision": "HOLD", "reasons": [],
            },
            "recommended_action": "Hold.",
        }
        reporter._save(report, "2024-01-15")

        json_path = mod.REPORTS_DIR / "2024-01-15_metrics.json"
        md_path = mod.REPORTS_DIR / "2024-01-15_report.md"
        assert json_path.exists()
        assert md_path.exists()

        # Restore
        mod.REPORTS_DIR = original
