from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import HTMLResponse, StreamingResponse
from loguru import logger

from forex_ai_system.ai_engine.signal_generator import SignalGenerator
from forex_ai_system.analytics import (
    AttributionReport,
    BaselineComparator,
    live_strategy_optimizer,
    meta_strategy_engine,
    validation_engine,
)
from forex_ai_system.analytics.attribution_report import to_json_serializable
from forex_ai_system.analytics.live_strategy_optimizer import TradeOutcome
from forex_ai_system.backtesting import BacktestEngine
from forex_ai_system.capital_management import CapitalManagementOrchestrator
from forex_ai_system.chatbot import ChatEngine
from forex_ai_system.config import get_settings
from forex_ai_system.core.autonomous_brain import autonomous_brain
from forex_ai_system.execution import (
    AuditLogger,
    BrokerFailoverSystem,
    EmergencyStopReason,
    EmergencyStopSystem,
    ExecutionMode,
    ExecutionSafetyGate,
    LatencyMonitor,
    LiveTradingOrchestrator,
    MT5BrokerAdapter,
    PositionSizingConfig,
    PositionSizingEngine,
    SafetyGateConfig,
    SimulatedBrokerAdapter,
)
from forex_ai_system.learning.scheduler import LearningScheduler
from forex_ai_system.market_data import DataProviderFactory
from forex_ai_system.risk_management import RiskManager
from forex_ai_system.database.models.user import UserRole
from forex_ai_system.database.repositories.user_repository import UserRepository
from forex_ai_system.database.session import get_async_session
from forex_ai_system.security import (
    create_access_token,
    create_refresh_token,
    get_current_active_user,
    hash_password,
    verify_password,
)
from sqlalchemy import select
from pydantic import BaseModel
from forex_ai_system.testing import ScenarioType
from forex_ai_system.testing.full_system_simulator import SimulatorSuite, get_simulator_suite
from forex_ai_system.trading_engine import TradeExecutor
from forex_ai_system.websocket.manager import WebSocketManager

settings = get_settings()
router = APIRouter()

signal_generator = SignalGenerator()
trade_executor = TradeExecutor()
risk_manager = RiskManager()
data_provider = DataProviderFactory.create_provider()
backtest_engine = BacktestEngine()
chat_engine = ChatEngine()

_sim_adapter = SimulatedBrokerAdapter()
_mt5_adapter = MT5BrokerAdapter() if settings.allow_trading else _sim_adapter
_failover = BrokerFailoverSystem(adapters=[_mt5_adapter, _sim_adapter])
_safety_gate = ExecutionSafetyGate(
    SafetyGateConfig(
        max_drawdown_pct=settings.max_drawdown_percent,
        max_consecutive_losses=5,
        max_open_positions=settings.max_open_trades,
    )
)
_sizing = PositionSizingEngine(
    PositionSizingConfig(
        max_risk_per_trade_pct=settings.max_risk_per_trade,
        base_lot_size=0.01,
    )
)
_audit_logger = AuditLogger()
_latency_monitor = LatencyMonitor()
_emergency_stop = EmergencyStopSystem(broker=_sim_adapter)

live_orchestrator = LiveTradingOrchestrator(
    failover_system=_failover,
    safety_gate=_safety_gate,
    position_sizing=_sizing,
    audit_logger=_audit_logger,
    latency_monitor=_latency_monitor,
    emergency_stop=_emergency_stop,
)

_capital_mgr = CapitalManagementOrchestrator(initial_balance=10000.0)


@router.get("/market/rates/{symbol}")
async def get_rates(
    symbol: str,
    timeframe: str = Query("1h", pattern="^(1m|5m|15m|30m|1h|4h|1d|1w)$"),
    bars: int = Query(100, ge=10, le=1000),
):
    df = await data_provider.get_rates(symbol.upper(), timeframe, bars)
    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"No data for {symbol}")
    return {
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "data": df.reset_index().to_dict(orient="records"),
    }


@router.get("/market/quote/{symbol}")
async def get_quote(symbol: str):
    tick = await data_provider.get_tick(symbol.upper())
    if tick is None:
        raise HTTPException(status_code=404, detail=f"No quote for {symbol}")
    return tick


@router.get("/analysis/signal/{symbol}")
async def get_signal(
    symbol: str,
    timeframe: str = Query("1h", pattern="^(1m|5m|15m|30m|1h|4h|1d|1w)$"),
    use_ml: bool = True,
    use_sentiment: bool = True,
):
    try:
        signal = await signal_generator.generate_signal(
            symbol.upper(), timeframe, use_ml, use_sentiment
        )
        await validation_engine.capture_signal(signal, symbol.upper(), timeframe)
        return {
            "symbol": signal.symbol,
            "direction": signal.direction,
            "confidence": signal.confidence,
            "strength": signal.strength,
            "entry_price": signal.entry_price,
            "stop_loss": signal.stop_loss,
            "take_profit": signal.take_profit,
            "risk_reward_ratio": signal.risk_reward_ratio,
            "timeframe": signal.timeframe,
            "reason": signal.reason,
            "market_regime": signal.market_regime,
            "volatility_state": signal.volatility_state,
            "ml_prediction": signal.ml_prediction,
            "ml_probability": signal.ml_probability,
            "sentiment_score": signal.sentiment_score,
            "multi_timeframe_alignment": signal.multi_timeframe_alignment,
            "edge_strength_score": signal.edge_strength_score,
            "explanation": signal.explanation,
            "timestamp": signal.timestamp.isoformat(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/analysis/indicators/{symbol}")
async def get_indicators(
    symbol: str,
    timeframe: str = Query("1h", pattern="^(1m|5m|15m|30m|1h|4h|1d|1w)$"),
):
    from forex_ai_system.indicators import TechnicalIndicatorCalculator
    calc = TechnicalIndicatorCalculator()
    df = await data_provider.get_rates(symbol.upper(), timeframe, 500)
    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"No data for {symbol}")
    indicators = calc.calculate_all(df)
    return {"symbol": symbol.upper(), "timeframe": timeframe, "indicators": indicators}


@router.post("/trading/open")
async def open_trade(
    trade_data: dict[str, Any],
    current_user: dict[str, Any] = Depends(get_current_active_user),
):
    try:
        result = await trade_executor.execute_signal(
            trade_data,
            user_id=current_user.get("id", 0),
            account_id=current_user.get("account_id", 0),
        )
        if result is None:
            raise HTTPException(status_code=500, detail="Trade execution failed")
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Trade execution failed: {e}")
        raise HTTPException(status_code=500, detail=f"Trade execution failed: {str(e)}")


@router.post("/trading/close/{ticket}")
async def close_trade(
    ticket: int,
    current_user: dict[str, Any] = Depends(get_current_active_user),
):
    try:
        result = await trade_executor.close_trade(ticket)
        if result is None:
            raise HTTPException(status_code=404, detail=f"Trade {ticket} not found")
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to close trade {ticket}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to close trade: {str(e)}")


@router.get("/trading/positions")
async def get_positions():
    try:
        positions = await data_provider.get_positions()
        if positions is None:
            return {"positions": [], "count": 0}
        return {"positions": positions, "count": len(positions)}
    except Exception as e:
        logger.error(f"Failed to get positions: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve positions")


@router.get("/trading/account")
async def get_account():
    try:
        account = await data_provider.get_account_info()
        if account is None:
            raise HTTPException(status_code=503, detail="Account information unavailable")
        return account
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get account info: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve account information")


@router.get("/risk/summary")
async def get_risk_summary(
    current_user: dict[str, Any] = Depends(get_current_active_user),
):
    try:
        summary = await risk_manager.get_risk_summary(
            user_id=current_user.get("id", 0),
            account_id=current_user.get("account_id", 0)
        )
        if summary is None:
            raise HTTPException(status_code=503, detail="Risk summary unavailable")
        return summary
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get risk summary: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve risk summary")


@router.post("/risk/validate")
async def validate_trade(
    trade_data: dict[str, Any],
    current_user: dict[str, Any] = Depends(get_current_active_user),
):
    try:
        result = await risk_manager.validate_trade(
            symbol=trade_data.get("symbol", ""),
            direction=trade_data.get("direction", ""),
            volume=trade_data.get("volume", 0.1),
            price=trade_data.get("price", 0),
            user_id=current_user.get("id", 0),
            account_id=current_user.get("account_id", 0),
        )
        return result
    except Exception as e:
        logger.error(f"Trade validation failed: {e}")
        raise HTTPException(status_code=500, detail=f"Trade validation failed: {str(e)}")


@router.post("/backtest/run")
async def run_backtest(backtest_config: dict[str, Any]):
    try:
        from datetime import timedelta

        symbol = backtest_config.get("symbol", "EURUSD")
        timeframe = backtest_config.get("timeframe", "1h")
        days = backtest_config.get("days", 30)
        initial_balance = backtest_config.get("initial_balance", 10000.0)

        if days <= 0:
            raise HTTPException(status_code=400, detail="Days must be greater than 0")
        if initial_balance <= 0:
            raise HTTPException(status_code=400, detail="Initial balance must be greater than 0")

        end = datetime.now(UTC)
        start = end - timedelta(days=days)

        def strategy(df, params=None):
            from forex_ai_system.indicators import TechnicalIndicatorCalculator
            calc = TechnicalIndicatorCalculator()
            indicators = calc.calculate_all(df)
            if indicators.get("ema_signal") == "buy" and indicators.get("rsi", 50) < 70:
                return {
                    "action": "buy",
                    "stop_loss": df["close"].iloc[-1] * 0.99,
                    "take_profit": df["close"].iloc[-1] * 1.01,
                    "confidence": 0.6,
                }
            elif indicators.get("ema_signal") == "sell" and indicators.get("rsi", 50) > 30:
                return {
                    "action": "sell",
                    "stop_loss": df["close"].iloc[-1] * 1.01,
                    "take_profit": df["close"].iloc[-1] * 0.99,
                    "confidence": 0.6,
                }
            return {"action": "hold"}

        result = await backtest_engine.run(strategy, symbol, timeframe, start, end, initial_balance)
        if result is None:
            raise HTTPException(status_code=500, detail="Backtest execution failed")
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Backtest failed: {e}")
        raise HTTPException(status_code=500, detail=f"Backtest failed: {str(e)}")


@router.get("/backtest/compare/{symbol}")
async def compare_strategies(
    symbol: str,
    timeframe: str = Query("1h", pattern="^(1m|5m|15m|30m|1h|4h|1d|1w)$"),
    days: int = Query(90, ge=7, le=365),
    initial_balance: float = Query(10000.0, ge=1000),
):
    try:
        comparator = BaselineComparator()
        result = await comparator.run_comparison(
            symbol=symbol.upper(),
            timeframe=timeframe,
            days=days,
            initial_balance=initial_balance,
        )
        return {
            "symbol": result.symbol,
            "timeframe": result.timeframe,
            "start_date": result.start_date,
            "end_date": result.end_date,
            "best_strategy": result.best_strategy,
            "ai_ranking": result.ai_ranking,
            "ai_outperforms_baselines": result.ai_outperforms_baselines,
            "statistical_tests": [
                {
                    "test_name": t.test_name,
                    "statistic": t.statistic,
                    "p_value": t.p_value,
                    "significant": t.significant,
                    "interpretation": t.interpretation,
                }
                for t in result.statistical_tests
            ],
            "strategies": {
                name: {
                    "total_trades": m.total_trades,
                    "win_rate": round(m.win_rate, 4),
                    "profit_factor": round(m.profit_factor, 4),
                    "sharpe_ratio": round(m.sharpe_ratio, 4),
                    "sortino_ratio": round(m.sortino_ratio, 4),
                    "max_drawdown_pct": round(m.max_drawdown_pct, 4),
                    "expectancy": round(m.expectancy, 4),
                    "total_return_pct": round(m.total_return_pct, 4),
                    "net_profit": round(m.net_profit, 2),
                    "false_signal_rate": round(m.false_signal_rate, 4),
                    "avg_win": round(m.avg_win, 2),
                    "avg_loss": round(m.avg_loss, 2),
                }
                for name, m in result.strategies.items()
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Baseline comparison failed: {e}")
        raise HTTPException(status_code=500, detail=f"Baseline comparison failed: {str(e)}")


@router.get("/backtest/attribution/{symbol}")
async def strategy_attribution(
    symbol: str,
    timeframe: str = Query("1h", pattern="^(1m|5m|15m|30m|1h|4h|1d|1w)$"),
    days: int = Query(90, ge=7, le=365),
    initial_balance: float = Query(10000.0, ge=1000),
    download: bool = Query(False),
):
    try:
        comparator = BaselineComparator()
        result = await comparator.generate_attribution_report(
            symbol=symbol.upper(),
            timeframe=timeframe,
            days=days,
            initial_balance=initial_balance,
        )
        if "error" in result:
            raise HTTPException(status_code=422, detail=result["error"])

        reports: dict[str, AttributionReport] = result["reports"]
        serialized = {
            "symbol": symbol.upper(),
            "timeframe": timeframe,
            "baselines": {
                name: to_json_serializable(report)
                for name, report in reports.items()
            },
        }

        if download:
            import json as _json
            from io import StringIO

            from fastapi.responses import StreamingResponse

            buf = StringIO()
            _json.dump(serialized, buf, indent=2)
            buf.seek(0)
            return StreamingResponse(
                iter([buf.getvalue()]),
                media_type="application/json",
                headers={"Content-Disposition": f"attachment; filename=attribution_{symbol.upper()}_{timeframe}.json"},
            )

        return serialized
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Strategy attribution failed: {e}")
        raise HTTPException(status_code=500, detail=f"Strategy attribution failed: {str(e)}")


@router.get("/backtest/attribution/{symbol}/dashboard")
async def attribution_dashboard(
    symbol: str,
    timeframe: str = Query("1h", pattern="^(1m|5m|15m|30m|1h|4h|1d|1w)$"),
    days: int = Query(90, ge=7, le=365),
):
    from pathlib import Path

    from fastapi.responses import HTMLResponse

    tmpl_path = Path(__file__).resolve().parent.parent / "static" / "attribution.html"
    if tmpl_path.exists():
        html = tmpl_path.read_text()
    else:
        html = "<html><body><h1>Attribution dashboard not found</h1></body></html>"
    return HTMLResponse(content=html)


@router.post("/news/analyze/{query}")
async def analyze_news(query: str):
    try:
        if not query or len(query.strip()) == 0:
            raise HTTPException(status_code=400, detail="Query cannot be empty")

        from forex_ai_system.news_analysis.news_collector import NewsAnalyzer
        analyzer = NewsAnalyzer()
        news = await analyzer.get_latest_news(query.upper())

        if news is None:
            raise HTTPException(status_code=500, detail="News analysis failed")

        return {"query": query.upper(), "articles": news, "count": len(news)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"News analysis failed: {e}")
        raise HTTPException(status_code=500, detail=f"News analysis failed: {str(e)}")


@router.get("/system/status")
async def system_status():
    try:
        mt5_status = await data_provider.health_check()
        account = await data_provider.get_account_info()

        account_info = {
            "login": account.get("login") if account else None,
            "server": account.get("server") if account else None,
            "balance": account.get("balance", 0) if account else 0,
            "equity": account.get("equity", 0) if account else 0,
            "currency": account.get("currency", "USD") if account else "USD",
        }

        return {
            "app_name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment.value,
            "mt5_connected": mt5_status,
            "trading_enabled": settings.allow_trading,
            "demo_mode": settings.demo_mode,
            "account": account_info,
            "features": {
                "news_sentiment": settings.enable_news_sentiment,
                "ml_predictions": settings.enable_ml_predictions,
                "backtesting": settings.enable_backtesting,
                "auto_trading": settings.enable_auto_trading,
                "dashboard": settings.enable_dashboard,
            },
            "timestamp": datetime.now(UTC).isoformat(),
        }
    except Exception as e:
        logger.error(f"System status check failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve system status")


_CHAT_TEMPLATE: str | None = None


def _load_chat_template() -> str:
    global _CHAT_TEMPLATE
    if _CHAT_TEMPLATE is None:
        tmpl_path = Path(__file__).resolve().parent.parent / "static" / "chat.html"
        if tmpl_path.exists():
            _CHAT_TEMPLATE = tmpl_path.read_text()
        else:
            _CHAT_TEMPLATE = "<html><body><h1>Chat UI not found</h1></body></html>"
    return _CHAT_TEMPLATE


@router.post("/meta-strategy/select")
async def meta_strategy_select(
    params: dict[str, Any],
):
    try:
        symbol = params.get("symbol", "EURUSD").upper()
        trading_session = params.get("trading_session", "london")
        market_regime = params.get("market_regime", "ranging")
        edge_score = params.get("edge_score", 50)
        volatility = params.get("volatility")
        spread = params.get("spread")

        decision = meta_strategy_engine.select_strategy(
            symbol,
            trading_session=trading_session,
            market_regime=market_regime,
            edge_score=edge_score,
            volatility=volatility,
            spread=spread,
        )
        return {
            "symbol": decision.symbol,
            "selected_strategy": decision.selected_strategy,
            "confidence": decision.confidence,
            "edge_score": decision.edge_score,
            "market_session": decision.market_session,
            "market_regime": decision.market_regime,
            "reason": decision.reason,
            "fallback_used": decision.fallback_used,
            "rejected_strategies": decision.rejected_strategies,
            "attribution_reference": decision.attribution_reference,
        }
    except Exception as e:
        logger.error(f"Meta strategy selection failed: {e}")
        raise HTTPException(status_code=500, detail=f"Meta strategy selection failed: {str(e)}")


@router.get("/meta-strategy/decision/{symbol}")
async def meta_strategy_decision(
    symbol: str,
    trading_session: str = Query("london", pattern="^(asian|london|new_york)$"),
    market_regime: str = Query("ranging", pattern="^(trending|ranging|high_volatility|low_volatility)$"),
    edge_score: int = Query(50, ge=0, le=100),
):
    try:
        decision = meta_strategy_engine.select_strategy(
            symbol.upper(),
            trading_session=trading_session,
            market_regime=market_regime,
            edge_score=edge_score,
        )
        return {
            "symbol": decision.symbol,
            "selected_strategy": decision.selected_strategy,
            "confidence": decision.confidence,
            "edge_score": decision.edge_score,
            "market_session": decision.market_session,
            "market_regime": decision.market_regime,
            "reason": decision.reason,
            "fallback_used": decision.fallback_used,
            "rejected_strategies": decision.rejected_strategies,
            "attribution_reference": decision.attribution_reference,
        }
    except Exception as e:
        logger.error(f"Meta strategy decision failed: {e}")
        raise HTTPException(status_code=500, detail=f"Meta strategy decision failed: {str(e)}")


@router.get("/meta-strategy/performance")
async def meta_strategy_performance():
    try:
        stats = meta_strategy_engine.get_performance_stats()
        history = meta_strategy_engine.get_selection_history(limit=100)
        return {"stats": stats, "recent_decisions": history}
    except Exception as e:
        logger.error(f"Meta strategy performance failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/meta-strategy/dashboard")
async def meta_strategy_dashboard():
    tmpl_path = Path(__file__).resolve().parent.parent / "static" / "meta_strategy_dashboard.html"
    if tmpl_path.exists():
        html = tmpl_path.read_text()
    else:
        html = "<html><body><h1>Meta-strategy dashboard not found</h1></body></html>"
    return HTMLResponse(content=html)


@router.post("/strategy-optimizer/update")
async def strategy_optimizer_update(
    params: dict[str, Any],
):
    try:
        symbol = params.get("symbol", "EURUSD").upper()
        outcomes_data = params.get("outcomes", [])
        for o in outcomes_data:
            outcome = TradeOutcome(
                strategy=o["strategy"],
                symbol=symbol,
                win=o["win"],
                profit_loss=o.get("profit_loss", 0.0),
                market_regime=o.get("market_regime", "ranging"),
                trading_session=o.get("trading_session", "london"),
                edge_score=o.get("edge_score", 50),
            )
            live_strategy_optimizer.record_outcome(outcome)
        update = live_strategy_optimizer.update_weights(symbol=symbol)
        return {
            "timestamp": update.timestamp.isoformat(),
            "symbol": update.symbol,
            "global_weights": update.global_weights,
            "regime_weights": update.regime_weights,
            "session_weights": update.session_weights,
            "weight_changes": update.weight_changes,
            "total_outcomes": update.recent_performance_summary.get("total_outcomes", 0),
            "reason": update.reason,
        }
    except Exception as e:
        logger.error(f"Strategy optimizer update failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/strategy-optimizer/weights")
async def strategy_optimizer_weights():
    try:
        return live_strategy_optimizer.get_weights()
    except Exception as e:
        logger.error(f"Strategy optimizer weights failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/strategy-optimizer/performance")
async def strategy_optimizer_performance():
    try:
        perf = live_strategy_optimizer.get_performance()
        history = live_strategy_optimizer.get_weight_history(limit=50)
        return {"performance": perf, "weight_history": history}
    except Exception as e:
        logger.error(f"Strategy optimizer performance failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/strategy-optimizer/dashboard")
async def strategy_optimizer_dashboard():
    tmpl_path = Path(__file__).resolve().parent.parent / "static" / "strategy_optimizer_dashboard.html"
    if tmpl_path.exists():
        html = tmpl_path.read_text()
    else:
        html = "<html><body><h1>Strategy optimizer dashboard not found</h1></body></html>"
    return HTMLResponse(content=html)


@router.post("/brain/step")
async def brain_step(params: dict[str, Any]):
    try:
        symbol = params.get("symbol", "EURUSD").upper()
        timeframe = params.get("timeframe", "1h")
        decision = await autonomous_brain.step(
            symbol, timeframe=timeframe, skip_safety=params.get("skip_safety", False)
        )
        return {
            "symbol": decision.symbol,
            "timestamp": decision.timestamp.isoformat(),
            "selected_strategy": decision.selected_strategy,
            "direction": decision.direction,
            "confidence": decision.confidence,
            "edge_score": decision.edge_score,
            "market_context": decision.market_context,
            "reason": decision.reason,
            "fallback_used": decision.fallback_used,
            "risk_check_passed": decision.risk_check_passed,
            "execution_trace": decision.execution_trace,
        }
    except Exception as e:
        logger.error(f"Brain step failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/brain/outcome")
async def brain_outcome(params: dict[str, Any]):
    try:
        symbol = params.get("symbol", "EURUSD")
        history = autonomous_brain.get_decision_history(limit=100)
        decision = next((d for d in history if d["symbol"] == symbol), None)
        if decision is None and history:
            decision = history[-1]

        from forex_ai_system.core.autonomous_brain import AutonomousDecision
        mock_decision = AutonomousDecision(
            symbol=symbol,
            timestamp=datetime.now(UTC),
            selected_strategy=params.get("strategy", "sma_crossover"),
            direction=params.get("direction", "FLAT"),
            confidence=params.get("confidence", 50.0),
            edge_score=params.get("edge_score", 50),
            strategy_weight_snapshot={},
            market_context={
                "regime": params.get("regime", "ranging"),
                "session": params.get("session", "london"),
                "volatility": None,
                "spread": None,
                "price": params.get("price", 1.0),
            },
            reason="Direct outcome recording",
            fallback_used=params.get("fallback_used", False),
            learning_adjustment_applied=True,
            risk_check_passed=True,
        )
        await autonomous_brain.record_outcome(
            mock_decision,
            win=params.get("win", True),
            profit_loss=params.get("profit_loss", 0.0),
        )
        return {"status": "recorded", "closed_loop_count": autonomous_brain._closed_loop_count}
    except Exception as e:
        logger.error(f"Brain outcome failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/brain/state")
async def brain_state():
    try:
        return autonomous_brain.get_state()
    except Exception as e:
        logger.error(f"Brain state failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/brain/performance")
async def brain_performance():
    try:
        perf = autonomous_brain.get_performance()
        history = autonomous_brain.get_decision_history(limit=100)
        return {"performance": perf, "recent_decisions": history}
    except Exception as e:
        logger.error(f"Brain performance failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/brain/reset-memory")
async def brain_reset_memory():
    try:
        autonomous_brain.reset_memory()
        return {"status": "memory_reset", "step_count": 0}
    except Exception as e:
        logger.error(f"Brain reset failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/brain/dashboard")
async def brain_dashboard():
    tmpl_path = Path(__file__).resolve().parent.parent / "static" / "autonomous_brain_dashboard.html"
    if tmpl_path.exists():
        html = tmpl_path.read_text()
    else:
        html = "<html><body><h1>Autonomous brain dashboard not found</h1></body></html>"
    return HTMLResponse(content=html)


@router.get("/chat")
async def chat_page():
    return HTMLResponse(content=_load_chat_template())


@router.post("/chat/message")
async def chat_message(data: dict[str, Any]):
    session_id = data.get("session_id", "default")
    message = data.get("message", "").strip()
    if not message:
        raise HTTPException(400, "Message cannot be empty")

    async def event_stream():
        yield "data: {}\n\n".format(json.dumps({"type": "start"}))
        full_response = ""
        async for chunk in chat_engine.process_message(session_id, message):
            full_response += chunk
            yield "data: {}\n\n".format(json.dumps({"type": "chunk", "text": chunk}))
        yield "data: {}\n\n".format(json.dumps({"type": "done", "full": full_response}))

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/chat/stream")
async def chat_stream(session_id: str = "default", message: str = ""):
    if not message.strip():
        raise HTTPException(400, "Message cannot be empty")

    async def event_stream():
        yield "data: {}\n\n".format(json.dumps({"type": "start"}))
        async for chunk in chat_engine.process_message(session_id, message):
            yield "data: {}\n\n".format(json.dumps({"type": "chunk", "text": chunk}))
        yield "data: {}\n\n".format(json.dumps({"type": "done"}))

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/chat/history/{session_id}")
async def chat_history(session_id: str = "default"):
    context = chat_engine.get_context(session_id)
    return {"session_id": session_id, "messages": context}


@router.get("/learning/status")
async def learning_status(request: Request):
    scheduler: LearningScheduler | None = getattr(request.app.state, "learning_scheduler", None)
    if scheduler is None:
        return {"status": "not_initialized"}
    return await scheduler.get_status()


@router.post("/learning/retrain")
async def trigger_retrain(request: Request):
    scheduler: LearningScheduler | None = getattr(request.app.state, "learning_scheduler", None)
    if scheduler is None:
        return {"status": "error", "message": "Learning scheduler not initialized"}
    await scheduler.trigger_immediate_retrain()
    return {"status": "retrain_triggered"}


@router.post("/execution/order")
async def execute_order(order_data: dict[str, Any]):
    try:
        result = await live_orchestrator.execute_trade(
            symbol=order_data.get("symbol", ""),
            direction=order_data.get("direction", ""),
            strategy_source=order_data.get("strategy_source", "api"),
            confidence=order_data.get("confidence", 0.5),
            edge_score=order_data.get("edge_score", 50),
            account_balance=order_data.get("account_balance", 10000.0),
            atr=order_data.get("atr"),
            spread=order_data.get("spread"),
            volatility=order_data.get("volatility"),
            session=order_data.get("session"),
            risk_multiplier=order_data.get("risk_multiplier", 1.0),
        )
        return result
    except Exception as e:
        logger.error(f"Execute order failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/execution/status")
async def get_execution_status():
    return live_orchestrator.get_status()


@router.get("/execution/positions")
async def get_execution_positions():
    try:
        positions = await live_orchestrator.get_positions()
        balance = await live_orchestrator.get_balance()
        return {
            "positions": positions,
            "count": len(positions),
            "balance": balance,
            "mode": live_orchestrator.state.mode.value,
        }
    except Exception as e:
        logger.error(f"Failed to get execution positions: {e}")
        raise HTTPException(status_code=500, detail="Failed to get positions")


@router.post("/execution/emergency-stop")
async def emergency_stop(
    reason: str = Query("manual"),
    triggered_by: str = Query("user"),
    details: str = Query(""),
):
    try:
        result = await live_orchestrator.trigger_emergency_stop(
            reason=EmergencyStopReason(reason),
            triggered_by=triggered_by,
            details=details,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/execution/emergency-resume")
async def emergency_resume(resolved_by: str = Query("user")):
    try:
        result = await live_orchestrator.emergency_resolve(resolved_by=resolved_by)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/execution/mode")
async def set_execution_mode(
    mode: str = Query(..., pattern="^(paper_trading|live_trading)$"),
    confirmation_token: str = Query(""),
):
    try:
        result = await live_orchestrator.set_mode(
            ExecutionMode(mode),
            confirmation_token=confirmation_token,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/execution/audit")
async def get_execution_audit(limit: int = Query(50, ge=1, le=1000)):
    return {
        "entries": live_orchestrator.audit_logger.get_recent(limit=limit),
        "stats": live_orchestrator.audit_logger.get_stats(),
        "chain_integrity": live_orchestrator.audit_logger.get_chain_integrity(),
    }


@router.get("/execution/safety-history")
async def get_safety_history():
    return {"history": live_orchestrator.safety_gate.history}


@router.get("/execution/failover-status")
async def get_failover_status():
    return live_orchestrator.failover_system.get_status()


@router.get("/execution/monitor")
async def get_execution_monitor():
    html_path = Path(__file__).resolve().parent.parent / "static" / "execution_monitor.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(), media_type="text/html")
    raise HTTPException(status_code=404, detail="Monitor page not found")


@router.get("/execution/dashboard")
async def get_execution_dashboard():
    positions = await live_orchestrator.get_positions()
    balance = await live_orchestrator.get_balance()
    return {
        "status": live_orchestrator.get_status(),
        "positions": positions,
        "balance": balance,
        "audit_recent": live_orchestrator.audit_logger.get_recent(limit=20),
        "safety_history": live_orchestrator.safety_gate.history,
    }


@router.get("/capital/status")
async def get_capital_status():
    return _capital_mgr.get_comprehensive_status()


@router.get("/capital/risk-of-ruin")
async def get_capital_risk_of_ruin():
    ruin = _capital_mgr.ruin_model.compute_ruin(_capital_mgr.state.total_balance)
    safe_risk = _capital_mgr.ruin_model.compute_max_safe_risk()
    return {
        "result": ruin.to_dict(),
        "max_safe_risk_pct": round(safe_risk, 4),
        "win_rate": round(_capital_mgr.ruin_model.win_rate, 4),
        "reward_to_risk": round(_capital_mgr.ruin_model.reward_to_risk, 4),
        "total_trades": _capital_mgr.state.total_trades,
    }


@router.get("/capital/allocation")
async def get_capital_allocation():
    return {
        "allocation": _capital_mgr.allocation.get_summary(),
        "regime_allocation": _capital_mgr.regime_adjuster.get_allocation().to_dict(),
        "strategy_weights": _capital_mgr.strategy_weighting.get_summary(),
    }


@router.post("/capital/reset-risk")
async def reset_capital_risk():
    _capital_mgr.reset_all()
    return {"status": "reset", "message": "All capital management state reset to defaults"}


@router.post("/capital/emergency-reduce")
async def capital_emergency_reduce(
    reduction_pct: float = Query(0.5, ge=0.1, le=1.0),
):
    _capital_mgr.allocation.apply_emergency_reduction(reduction_pct)
    return {
        "status": "emergency_reduction_applied",
        "reduction_pct": reduction_pct,
        "allocation": _capital_mgr.allocation.get_summary(),
    }


@router.get("/capital/dashboard")
async def get_capital_dashboard():
    html_path = Path(__file__).resolve().parent.parent / "static" / "capital_protection.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(), media_type="text/html")
    raise HTTPException(status_code=404, detail="Capital protection dashboard not found")


@router.post("/simulation/run")
async def run_simulation(params: dict[str, Any]):
    scenario_str = params.get("scenario", "normal_market")
    try:
        scenario = ScenarioType(scenario_str)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown scenario: {scenario_str}")
    suite: SimulatorSuite = get_simulator_suite()
    try:
        result = await suite.run_single(scenario)
        suite.results[scenario.value] = result
        suite.save_reports()
        return result.to_dict()
    except Exception as e:
        logger.error(f"Simulation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/simulation/status")
async def get_simulation_status():
    suite: SimulatorSuite = get_simulator_suite()
    return suite.get_status()


@router.get("/simulation/report")
async def get_simulation_report():
    suite: SimulatorSuite = get_simulator_suite()
    report = suite.get_report()
    if "error" in report:
        raise HTTPException(status_code=404, detail=report["error"])
    return report


@router.get("/simulation/readiness")
async def get_simulation_readiness():
    suite: SimulatorSuite = get_simulator_suite()
    return suite.get_readiness()


@router.get("/simulation/dashboard")
async def get_simulation_dashboard():
    html_path = Path(__file__).resolve().parent.parent / "static" / "system_simulation.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(), media_type="text/html")
    raise HTTPException(status_code=404, detail="Simulation dashboard not found")


# --- Auth routes ---

class AuthRegister(BaseModel):
    username: str
    email: str
    password: str

class AuthLogin(BaseModel):
    username: str
    password: str

@router.post("/auth/register")
async def register(data: AuthRegister, session=Depends(get_async_session)):
    from forex_ai_system.database.models.user import User
    result = await session.execute(select(User).where(
        (User.username == data.username) | (User.email == data.email)
    ))
    if result.scalar_one_or_none():
        raise HTTPException(400, "Username or email already exists")
    repo = UserRepository(session)
    user = await repo.create_user(
        username=data.username,
        email=data.email,
        password_hash=hash_password(data.password),
        role=UserRole.ADMIN,
    )
    return {"id": user.id, "username": user.username, "role": user.role.value}

@router.post("/auth/login")
async def login(data: AuthLogin, session=Depends(get_async_session)):
    from forex_ai_system.database.models.user import User
    result = await session.execute(select(User).where(User.username == data.username))
    user = result.scalar_one_or_none()
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    access = create_access_token({"sub": user.username, "role": user.role.value})
    refresh = create_refresh_token({"sub": user.username})
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer"}

@router.get("/auth/me")
async def auth_me(
    current=Depends(get_current_active_user),
    session=Depends(get_async_session),
):
    from forex_ai_system.database.models.user import User
    result = await session.execute(select(User).where(User.username == current["sub"]))
    user = result.scalar_one_or_none()
    if not user:
        return {"sub": current.get("sub"), "role": current.get("role"), "email": ""}
    return {"sub": user.username, "role": user.role.value, "email": user.email}

# --- End auth routes ---

# --- Admin routes ---

@router.get("/admin/users")
async def admin_users(session=Depends(get_async_session), current=Depends(get_current_active_user)):
    if current.get("role") != "admin":
        raise HTTPException(403, "Admin only")
    from forex_ai_system.database.models.user import User
    result = await session.execute(select(User))
    users = result.scalars().all()
    return [{"id": u.id, "username": u.username, "email": u.email, "role": u.role.value,
             "is_active": u.is_active, "created_at": str(u.created_at) if hasattr(u, 'created_at') and u.created_at else None}
            for u in users]

@router.delete("/admin/users/{user_id}")
async def admin_delete_user(user_id: int, session=Depends(get_async_session), current=Depends(get_current_active_user)):
    if current.get("role") != "admin":
        raise HTTPException(403, "Admin only")
    from forex_ai_system.database.models.user import User
    user = await session.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    await session.delete(user)
    return {"ok": True}

@router.get("/admin/events")
async def admin_events(lines: int = 50):
    import os
    import glob
    log_paths = [
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "logs", "system.log")),
        "/home/jayl/VINNYBOT/AICHATBOT/forex_ai_system/logs/system.log",
        "/tmp/api.log",
    ]
    events = []
    for lp in log_paths:
        try:
            with open(lp) as f:
                all_lines = f.readlines()
                for line in all_lines[-lines:]:
                    events.append(line.strip())
            if events:
                break
        except FileNotFoundError:
            continue
    if not events:
        events = ["No log file found"]
    return {"events": events}

@router.get("/admin/config")
async def admin_config(current=Depends(get_current_active_user)):
    if current.get("role") != "admin":
        raise HTTPException(403, "Admin only")
    return {
        "demo_mode": settings.demo_mode,
        "allow_trading": settings.allow_trading,
        "enable_news_sentiment": settings.enable_news_sentiment,
        "enable_ml_predictions": settings.enable_ml_predictions,
        "enable_backtesting": settings.enable_backtesting,
        "enable_auto_trading": settings.enable_auto_trading,
        "enable_dashboard": settings.enable_dashboard,
        "data_provider": "yfinance",
        "environment": settings.environment.value,
    }

@router.get("/admin/performance")
async def admin_performance():
    mt5_status = await data_provider.health_check()
    account = await data_provider.get_account_info()
    return {
        "mt5_connected": mt5_status,
        "account_balance": account.get("balance", 0) if account else 0,
        "account_equity": account.get("equity", 0) if account else 0,
        "open_positions": len(await data_provider.get_positions()),
        "uptime_seconds": (datetime.now(UTC) - _start_time).seconds if '_start_time' in dir() else 0,
    }

class ConfigUpdate(BaseModel):
    demo_mode: bool | None = None
    allow_trading: bool | None = None
    enable_news_sentiment: bool | None = None
    enable_ml_predictions: bool | None = None
    enable_backtesting: bool | None = None
    enable_auto_trading: bool | None = None
    enable_dashboard: bool | None = None

@router.put("/admin/config")
async def admin_update_config(data: ConfigUpdate, current=Depends(get_current_active_user)):
    if current.get("role") != "admin":
        raise HTTPException(403, "Admin only")
    import os
    env_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".env"))
    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    key_map = {
        "demo_mode": "DEMO_MODE",
        "allow_trading": "ALLOW_TRADING",
        "enable_news_sentiment": "ENABLE_NEWS_SENTIMENT",
        "enable_ml_predictions": "ENABLE_ML_PREDICTIONS",
        "enable_backtesting": "ENABLE_BACKTESTING",
        "enable_auto_trading": "ENABLE_AUTO_TRADING",
        "enable_dashboard": "ENABLE_DASHBOARD",
    }
    try:
        with open(env_path) as f:
            lines = f.readlines()
        with open(env_path, "w") as f:
            for line in lines:
                stripped = line.strip()
                for key, env_key in key_map.items():
                    if key in updates and stripped.startswith(env_key + "="):
                        f.write(f"{env_key}={str(updates[key]).lower()}\n")
                        del updates[key]
                        break
                else:
                    f.write(line)
            for key, val in updates.items():
                env_key = key_map.get(key)
                if env_key:
                    f.write(f"{env_key}={str(val).lower()}\n")
        for key, val in data.model_dump().items():
            if val is not None and hasattr(settings, key):
                setattr(settings, key, val)
    except Exception as e:
        raise HTTPException(500, f"Failed to update config: {e}")
    return {"ok": True, "updated": list(data.model_dump(exclude_none=True).keys())}

@router.get("/admin/events/stream")
async def admin_events_stream(request: Request):
    import os, asyncio
    log_paths = [
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "logs", "system.log")),
        "/home/jayl/VINNYBOT/AICHATBOT/forex_ai_system/logs/system.log",
        "/tmp/api.log",
    ]
    log_path = None
    for lp in log_paths:
        if os.path.exists(lp):
            log_path = lp
            break
    if not log_path:
        async def no_log():
            yield f"data: {json.dumps({'line': 'No log file found'})}\n\n"
        return StreamingResponse(no_log(), media_type="text/event-stream")

    async def event_stream():
        with open(log_path) as f:
            f.seek(0, 2)
            while True:
                line = f.readline()
                if line:
                    yield f"data: {json.dumps({'line': line.rstrip()})}\n\n"
                else:
                    await asyncio.sleep(0.5)
                    if await request.is_disconnected():
                        break

    return StreamingResponse(event_stream(), media_type="text/event-stream")

class AdminProfileUpdate(BaseModel):
    username: str | None = None
    email: str | None = None
    password: str | None = None
    current_password: str | None = None

@router.put("/admin/profile")
async def admin_update_profile(
    data: AdminProfileUpdate,
    session=Depends(get_async_session),
    current=Depends(get_current_active_user),
):
    if current.get("role") != "admin":
        raise HTTPException(403, "Admin only")
    from forex_ai_system.database.models.user import User
    result = await session.execute(select(User).where(User.username == current["sub"]))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(404, "User not found")

    if data.current_password and not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")

    if data.username and data.username != user.username:
        dup = await session.execute(select(User).where(User.username == data.username))
        if dup.scalar_one_or_none():
            raise HTTPException(400, "Username already taken")
        user.username = data.username

    if data.email and data.email != user.email:
        dup = await session.execute(select(User).where(User.email == data.email))
        if dup.scalar_one_or_none():
            raise HTTPException(400, "Email already in use")
        user.email = data.email

    if data.password:
        user.password_hash = hash_password(data.password)

    await session.flush()
    await session.refresh(user)
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role.value,
    }

# --- End admin routes ---

@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, request: Request):
    ws_manager: WebSocketManager = request.app.state.ws_manager
    await ws_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "")

            if msg_type == "subscribe":
                channel = data.get("channel", "prices")
                await ws_manager.subscribe(websocket, channel)
                await websocket.send_json({"type": "subscribed", "channel": channel})

            elif msg_type == "ping":
                await websocket.send_json(
                    {"type": "pong", "timestamp": datetime.now(UTC).isoformat()}
                )

            elif msg_type == "get_price":
                symbol = data.get("symbol", "EURUSD")
                tick = await data_provider.get_tick(symbol)
                await websocket.send_json({"type": "price", "data": tick})

            elif msg_type == "chat":
                session_id = data.get("session_id", f"ws_{id(websocket)}")
                message = data.get("message", "").strip()
                if message:
                    await websocket.send_json({"type": "chat_start"})
                    async for chunk in chat_engine.process_message(session_id, message):
                        await websocket.send_json({"type": "chat_chunk", "text": chunk})
                    await websocket.send_json({"type": "chat_done"})

    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        ws_manager.disconnect(websocket)
