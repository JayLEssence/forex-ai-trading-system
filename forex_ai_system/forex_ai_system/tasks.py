"""Celery task definitions for Forex AI System.

This module defines async tasks that can be run by the Celery worker.
Tasks handle long-running operations like backtesting, data collection, and analysis.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict

from celery import Celery, Task
from celery.schedules import crontab
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()

# Initialize Celery app
app = Celery(
    "forex_ai_system",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=30 * 60,  # Hard time limit: 30 minutes
    task_soft_time_limit=25 * 60,  # Soft time limit: 25 minutes
)


class CallbackTask(Task):
    """Task class with error callback support."""

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Called when task fails."""
        logger.error(f"Task {task_id} failed: {exc}")

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        """Called when task is retried."""
        logger.warning(f"Task {task_id} retrying: {exc}")

    def on_success(self, result, task_id, args, kwargs):
        """Called when task succeeds."""
        logger.info(f"Task {task_id} completed successfully")


app.Task = CallbackTask


@app.task(name="backtest_strategy", bind=True)
def backtest_strategy(self, symbol: str, timeframe: str, days: int = 30) -> dict:
    """Run backtest for a trading strategy.

    Args:
        symbol: Currency pair (e.g., "EURUSD")
        timeframe: Timeframe (e.g., "1h", "4h", "1d")
        days: Number of days to backtest

    Returns:
        Backtest results with performance metrics
    """
    try:
        logger.info(f"Starting backtest for {symbol} {timeframe} ({days} days)")

        from datetime import UTC, datetime, timedelta

        from forex_ai_system.backtesting.engine import BacktestEngine

        engine = BacktestEngine()
        end = datetime.now(UTC)
        start = end - timedelta(days=days)

        result = asyncio.run(engine.run(symbol, timeframe, start, end))
        logger.info(f"Backtest completed for {symbol}")
        return asdict(result)

    except Exception as e:
        logger.error(f"Backtest failed: {e}")
        raise


@app.task(name="analyze_symbol", bind=True)
def analyze_symbol(self, symbol: str, timeframe: str = "1h") -> dict:
    """Analyze a currency pair and generate trading signal.

    Args:
        symbol: Currency pair (e.g., "EURUSD")
        timeframe: Timeframe for analysis

    Returns:
        Trading signal with confidence and analysis
    """
    try:
        logger.info(f"Analyzing {symbol} on {timeframe}")

        from forex_ai_system.ai_engine.signal_generator import SignalGenerator

        generator = SignalGenerator()
        signal = asyncio.run(generator.generate_signal(symbol, timeframe))
        logger.info(f"Signal generated for {symbol}: {signal.direction} ({signal.confidence})")
        return signal.dict() if hasattr(signal, "dict") else signal

    except Exception as e:
        logger.error(f"Analysis failed for {symbol}: {e}")
        raise


@app.task(name="collect_market_data", bind=True)
def collect_market_data(self, symbol: str, timeframe: str = "1h") -> dict:
    """Collect market data for a symbol.

    Args:
        symbol: Currency pair
        timeframe: Timeframe for data collection

    Returns:
        Market data and price information
    """
    try:
        logger.info(f"Collecting market data for {symbol} {timeframe}")

        from forex_ai_system.market_data import DataProviderFactory

        provider = DataProviderFactory.create_provider()
        rates = asyncio.run(provider.get_rates(symbol, timeframe, bars=500))
        tick = asyncio.run(provider.get_tick(symbol))

        logger.info(f"Market data collected for {symbol}")
        return {"rates": rates.to_dict() if rates is not None else None, "tick": tick}

    except Exception as e:
        logger.error(f"Data collection failed for {symbol}: {e}")
        raise


@app.task(name="analyze_news", bind=True)
def analyze_news(self, query: str) -> dict:
    """Analyze news and sentiment for a currency.

    Args:
        query: Currency or news query (e.g., "USD", "EUR")

    Returns:
        News articles with sentiment analysis
    """
    try:
        logger.info(f"Analyzing news for {query}")

        from forex_ai_system.news_analysis.news_collector import NewsAnalyzer

        analyzer = NewsAnalyzer()
        news = asyncio.run(analyzer.get_latest_news(query))
        logger.info(f"News analysis complete for {query}: {len(news)} articles")
        return {"query": query, "articles": news, "count": len(news)}

    except Exception as e:
        logger.error(f"News analysis failed for {query}: {e}")
        raise


@app.task(name="system_health_check", bind=True)
def system_health_check(self) -> dict:
    """Check system health and component status.

    Returns:
        Health status of all system components
    """
    try:
        logger.info("Running system health check")

        from datetime import UTC, datetime

        from forex_ai_system.market_data import DataProviderFactory

        provider = DataProviderFactory.create_provider()
        mt5_status = asyncio.run(provider.health_check())
        account = asyncio.run(provider.get_account_info())

        health = {
            "status": "healthy" if mt5_status else "degraded",
            "mt5": mt5_status,
            "account": account is not None,
            "timestamp": datetime.now(UTC).isoformat(),
        }

        logger.info(f"Health check complete: {health['status']}")
        return health

    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}




@app.task(name="periodic_signal_generation", bind=True)
def periodic_signal_generation(self, symbols: list[str] | None = None) -> dict:
    """Generate trading signals for multiple symbols (periodic task).

    Args:
        symbols: List of symbols to analyze (defaults to major pairs)

    Returns:
        Dictionary of signals for each symbol
    """
    if symbols is None:
        symbols = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "NZDUSD"]

    try:
        logger.info(f"Generating signals for {symbols}")

        from forex_ai_system.ai_engine.signal_generator import SignalGenerator

        generator = SignalGenerator()
        signals = {}

        for symbol in symbols:
            try:
                signal = asyncio.run(generator.generate_signal(symbol, "1h"))
                signals[symbol] = {
                    "direction": signal.direction,
                    "confidence": signal.confidence,
                    "entry_price": signal.entry_price,
                    "stop_loss": signal.stop_loss,
                    "take_profit": signal.take_profit,
                }
            except Exception as e:
                logger.error(f"Failed to generate signal for {symbol}: {e}")
                signals[symbol] = {"error": str(e)}

        logger.info(f"Generated {len(signals)} signals")
        return signals

    except Exception as e:
        logger.error(f"Periodic signal generation failed: {e}")
        raise


# Set up periodic tasks (beat schedule)
app.conf.beat_schedule = {
    "periodic-signal-generation": {
        "task": "periodic_signal_generation",
        "schedule": crontab(minute="*/30"),  # Every 30 minutes
        "args": (None,),
    },
    "system-health-check": {
        "task": "system_health_check",
        "schedule": crontab(minute="*/5"),  # Every 5 minutes
        "args": (),
    },
}

logger.info("Celery app configured with tasks")
