from __future__ import annotations

from fastapi import FastAPI
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()


_monitoring_initialized = False


def setup_monitoring(app: FastAPI):
    global _monitoring_initialized
    if _monitoring_initialized:
        return
    try:
        from prometheus_client import REGISTRY, Counter, Gauge, Histogram, generate_latest
        from starlette.responses import Response

        existing = {s.name for s in REGISTRY.collect()}

        if "http_requests_total" not in existing:
            http_requests_total = Counter(
                "http_requests_total",
                "Total HTTP requests",
                ["method", "endpoint", "status"],
            )

            http_request_duration = Histogram(
                "http_request_duration_seconds",
                "HTTP request duration",
                ["method", "endpoint"],
                buckets=(0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0),
            )

            Gauge("websocket_active_connections", "Active WebSocket connections")
            Gauge("forex_open_positions", "Number of open trading positions")
            Gauge("forex_account_balance", "Current account balance", ["currency"])
            Counter("forex_signals_generated_total", "Total trading signals generated", ["symbol", "direction"])
            Counter("forex_trades_executed_total", "Total trades executed", ["symbol", "direction", "status"])
        else:
            http_requests_total = REGISTRY.get("http_requests_total")
            http_request_duration = REGISTRY.get("http_request_duration_seconds")

        @app.middleware("http")
        async def monitor_requests(request, call_next):
            import time
            start = time.time()
            response = await call_next(request)
            duration = time.time() - start

            http_requests_total.labels(
                method=request.method,
                endpoint=request.url.path,
                status=response.status_code,
            ).inc()

            http_request_duration.labels(
                method=request.method,
                endpoint=request.url.path,
            ).observe(duration)

            return response

        @app.get("/metrics")
        async def metrics():
            return Response(
                content=generate_latest(REGISTRY),
                media_type="text/plain",
            )

        _monitoring_initialized = True
        logger.info("Prometheus monitoring initialized")

    except ImportError:
        logger.warning("prometheus_client not installed. Monitoring disabled.")
    except Exception as e:
        logger.warning("Prometheus monitoring setup issue: {}", e)
