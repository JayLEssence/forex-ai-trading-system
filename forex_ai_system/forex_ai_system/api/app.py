from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger

from forex_ai_system.analytics.scheduler import ValidationScheduler
from forex_ai_system.api.middleware import (
    LoggingMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)
from forex_ai_system.api.routes import router as api_router
from forex_ai_system.api.validation_routes import router as validation_router
from forex_ai_system.config import get_settings
from forex_ai_system.database.session import close_db, init_db
from forex_ai_system.learning.scheduler import LearningScheduler
from forex_ai_system.logging.setup import setup_logging
from forex_ai_system.monitoring.setup import setup_monitoring
from forex_ai_system.websocket.manager import WebSocketManager

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    setup_logging()
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")

    await init_db()

    ws_manager = WebSocketManager()
    app.state.ws_manager = ws_manager

    if settings.enable_dashboard:
        logger.info("Dashboard enabled")

    if settings.telegram_bot_token and settings.telegram_bot_token != "your-bot-token-here":
        from forex_ai_system.chatbot import ForexTradingBot

        bot = ForexTradingBot()
        await bot.initialize()

        if settings.telegram_webhook_url:
            await bot.set_webhook(settings.telegram_webhook_url)
        else:
            asyncio.create_task(bot.start_polling())

        logger.info("Telegram bot started")

    try:
        learning_scheduler = LearningScheduler()
        await learning_scheduler.start()
        app.state.learning_scheduler = learning_scheduler
    except Exception as e:
        logger.warning(f"Learning scheduler failed to start: {e}")
        app.state.learning_scheduler = None

    try:
        validation_scheduler = ValidationScheduler()
        await validation_scheduler.start()
        app.state.validation_scheduler = validation_scheduler
    except Exception as e:
        logger.warning(f"Validation scheduler failed to start: {e}")
        app.state.validation_scheduler = None

    logger.info(f"System startup complete: {settings.app_name} v{settings.app_version}")

    yield

    if app.state.validation_scheduler is not None:
        await app.state.validation_scheduler.stop()
    if app.state.learning_scheduler is not None:
        await app.state.learning_scheduler.stop()
    await ws_manager.close_all()
    await close_db()
    logger.info("Application shutdown complete")


def create_application() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Institutional-Grade AI Forex Trading System",
        lifespan=lifespan,
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(LoggingMiddleware)
    app.add_middleware(RateLimitMiddleware)

    if settings.prometheus_enabled:
        setup_monitoring(app)

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    app.include_router(validation_router, prefix=settings.api_v1_prefix)

    static_dir = Path(__file__).resolve().parent.parent / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/")
    async def root_redirect():
        return RedirectResponse(url=f"{settings.api_v1_prefix}/chat")

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.error(f"Unhandled exception: {exc}")
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "path": request.url.path},
        )

    @app.get("/health")
    async def health_check():
        return {
            "status": "healthy",
            "version": settings.app_version,
            "environment": settings.environment.value,
        }

    return app
