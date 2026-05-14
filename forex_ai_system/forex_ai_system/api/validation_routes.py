from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from loguru import logger

from forex_ai_system.analytics import validation_engine
from forex_ai_system.analytics.insight_generator import InsightGenerator
from forex_ai_system.analytics.scheduler import ValidationScheduler
from forex_ai_system.monitoring.execution_quality import get_execution_quality
from forex_ai_system.validation.go_no_go import get_go_no_go
from forex_ai_system.validation.paper_trading_manager import get_paper_manager
from forex_ai_system.validation.readiness_scorer import ReadinessInputs, get_readiness_scorer
from forex_ai_system.validation.reporter import get_reporter

router = APIRouter(prefix="/validation", tags=["validation"])
insight_gen = InsightGenerator()
_scheduler: ValidationScheduler | None = None


def get_scheduler(request: Request) -> ValidationScheduler:
    sched: ValidationScheduler | None = getattr(request.app.state, "validation_scheduler", None)
    if sched is None:
        raise HTTPException(status_code=503, detail="Validation scheduler not initialized")
    return sched


@router.get("/status")
async def validation_status(request: Request):
    try:
        sched = get_scheduler(request)
        status = await sched.get_status()
        return {"status": "ok", "data": status}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Validation status error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/metrics")
async def validation_metrics():
    try:
        metrics = await validation_engine.get_dashboard_metrics()
        insights = await insight_gen.generate_insights()
        return {"status": "ok", "data": {"metrics": metrics, "insights": insights}}
    except Exception as e:
        logger.error(f"Validation metrics error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/signals")
async def list_signals(
    symbol: str | None = Query(None),
    direction: str | None = Query(None, pattern="^(buy|sell|neutral)$"),
    outcome: str | None = Query(
        None, pattern="^(correct|incorrect|neutral|partial_success|pending)$"
    ),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    try:
        result = await validation_engine.get_signals(
            symbol=symbol, direction=direction, outcome=outcome, limit=limit, offset=offset
        )
        return {"status": "ok", "data": result}
    except Exception as e:
        logger.error(f"List signals error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/performance/{symbol}")
async def symbol_performance(symbol: str):
    try:
        perf = await validation_engine.get_performance(symbol=symbol.upper())
        if perf.get("total_signals", 0) == 0:
            raise HTTPException(status_code=404, detail=f"No validation data for {symbol.upper()}")
        return {"status": "ok", "data": perf}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Symbol performance error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/edge-analysis")
async def edge_analysis():
    try:
        analysis = await validation_engine.get_edge_score_analysis()
        return {"status": "ok", "data": analysis}
    except Exception as e:
        logger.error(f"Edge analysis error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/readiness")
async def get_readiness():
    try:
        eq = get_execution_quality()
        metrics = eq.get_metrics()
        scorer = get_readiness_scorer()
        inputs = ReadinessInputs(
            signal_consistency=0.5,
            paper_trading_profitability=0.0,
            failover_success_rate=metrics.get("reliability", {})
            .get("execution_reliability_pct", 100.0),
            execution_avg_latency_ms=metrics.get("overall", {}).get("avg_ms", 0.0),
        )
        result = scorer.compute(inputs)
        return {"status": "ok", "data": result}
    except Exception as e:
        logger.error(f"Readiness error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/report/today")
async def get_report_today():
    try:
        reporter = get_reporter()
        report = await reporter.generate_today()
        return {"status": "ok", "data": report}
    except Exception as e:
        logger.error(f"Daily report error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/go-no-go")
async def evaluate_go_no_go(
    max_drawdown_pct: float = Query(0.0),
    last_7d_win_rate: float = Query(0.0),
    last_7d_return_pct: float = Query(0.0),
    system_health: float = Query(100.0),
    consecutive_losses: int = Query(0),
    risk_of_ruin_pct: float = Query(0.0),
):
    try:
        eq = get_execution_quality()
        execution_reliability = eq.execution_reliability
        scorer = get_readiness_scorer()
        inputs = ReadinessInputs(
            max_drawdown_pct=max_drawdown_pct,
            failover_success_rate=execution_reliability,
            risk_of_ruin_pct=risk_of_ruin_pct,
        )
        readiness_result = scorer.compute(inputs)
        readiness_score = readiness_result["readiness_score"]

        gng = get_go_no_go()
        result = gng.evaluate(
            readiness_score=readiness_score,
            max_drawdown_pct=max_drawdown_pct,
            last_7d_win_rate=last_7d_win_rate,
            last_7d_return_pct=last_7d_return_pct,
            system_health=system_health,
            execution_reliability=execution_reliability,
            consecutive_losses=consecutive_losses,
            risk_of_ruin_pct=risk_of_ruin_pct,
        )
        return {"status": "ok", "data": result.to_dict()}
    except Exception as e:
        logger.error(f"Go/no-go error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/paper/start")
async def start_paper_trading(
    duration_days: int = Query(7, ge=1, le=90),
    initial_balance: float = Query(10000.0, ge=100),
):
    try:
        mgr = get_paper_manager()
        session = await mgr.start_session(
            duration_days=duration_days,
            initial_balance=initial_balance,
        )
        return {"status": "ok", "data": session.to_dict()}
    except Exception as e:
        logger.error(f"Paper start error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/paper/status")
async def paper_trading_status():
    try:
        mgr = get_paper_manager()
        return {"status": "ok", "data": mgr.get_status()}
    except Exception as e:
        logger.error(f"Paper status error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/paper/stop")
async def stop_paper_trading():
    try:
        mgr = get_paper_manager()
        if not mgr.active:
            raise HTTPException(status_code=400, detail="No active paper trading session")
        session = await mgr.stop_session()
        return {"status": "ok", "data": session.to_dict()}
    except Exception as e:
        logger.error(f"Paper stop error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
