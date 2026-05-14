from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from loguru import logger
from sqlalchemy.ext.asyncio import create_async_engine

from forex_ai_system.config import get_settings

settings = get_settings()

MAX_RETRIES = 5
BASE_DELAY = 1.0
MAX_DELAY = 32.0
CIRCUIT_BREAKER_THRESHOLD = 3
CIRCUIT_BREAKER_RESET_SECONDS = 300


class DatabaseCircuitBreaker:
    def __init__(self):
        self.failure_count = 0
        self.last_failure: datetime | None = None
        self.is_open = False
        self.threshold = CIRCUIT_BREAKER_THRESHOLD
        self.reset_seconds = CIRCUIT_BREAKER_RESET_SECONDS

    def record_success(self):
        self.failure_count = 0
        self.is_open = False

    def record_failure(self):
        self.failure_count += 1
        self.last_failure = datetime.now(UTC)
        if self.failure_count >= self.threshold:
            self.is_open = True
            logger.warning(f"Database circuit breaker OPEN ({self.failure_count} failures)")

    def can_proceed(self) -> bool:
        if not self.is_open:
            return True
        if self.last_failure and (datetime.now(UTC) - self.last_failure).total_seconds() > self.reset_seconds:
            logger.info("Database circuit breaker resetting (timeout elapsed)")
            self.is_open = False
            self.failure_count = 0
            return True
        return False

    @property
    def state(self) -> str:
        if self.is_open:
            return "open"
        if self.failure_count > 0:
            return "half-open"
        return "closed"


circuit_breaker = DatabaseCircuitBreaker()


async def wait_with_backoff(attempt: int):
    delay = min(BASE_DELAY * (2 ** (attempt - 1)) + (attempt - 1) * 0.5, MAX_DELAY)
    logger.info(f"Database retry {attempt}/{MAX_RETRIES} in {delay:.1f}s")
    await asyncio.sleep(delay)


async def create_resilient_engine() -> Any:
    url = settings.database_url_async
    engine = create_async_engine(
        url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_use_lifo=True,
        echo=settings.db_echo_sql,
        connect_args={
            "command_timeout": 30,
            "timeout": 30,
        },
    )
    return engine


async def verify_connection(engine: Any) -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(
                __import__("sqlalchemy").text("SELECT 1")
            )
        return True
    except Exception as e:
        logger.warning(f"Database connection verification failed: {e}")
        return False


async def get_health_status() -> dict[str, Any]:
    from forex_ai_system.database.session import async_engine
    is_connected = False
    if async_engine is not None:
        is_connected = await verify_connection(async_engine)
    return {
        "status": "healthy" if is_connected else "degraded",
        "circuit_breaker": circuit_breaker.state,
        "failure_count": circuit_breaker.failure_count,
        "pool_size": settings.db_pool_size,
        "database_url": settings.database_url.split("@")[-1] if "@" in settings.database_url else "unknown",
    }
