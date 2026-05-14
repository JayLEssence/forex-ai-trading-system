from __future__ import annotations

import asyncio
import random
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

from loguru import logger

from forex_ai_system.utils.exceptions import ForexAISystemError

F = TypeVar("F", bound=Callable[..., Any])


class RetryBudget:
    def __init__(self, max_retries: int = 3, base_delay: float = 1.0, max_delay: float = 60.0, jitter: bool = True):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.jitter = jitter

    def get_delay(self, attempt: int) -> float:
        delay = min(self.base_delay * (2 ** (attempt - 1)), self.max_delay)
        if self.jitter:
            delay *= 0.5 + random.random() * 0.5
        return delay


def async_retry(
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    jitter: bool = True,
    retryable_exceptions: tuple[type[Exception], ...] | None = None,
    component: str = "",
):
    budget = RetryBudget(max_retries, base_delay, max_delay, jitter)

    def decorator(func: F) -> F:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exception: Exception | None = None
            for attempt in range(1, max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except retryable_exceptions as e:
                    last_exception = e
                    delay = budget.get_delay(attempt)
                    logger.warning(
                        f"Retry {attempt}/{max_retries} for {func.__name__}"
                        f"{f' [{component}]' if component else ''}"
                        f" in {delay:.1f}s: {e}"
                    )
                    if attempt < max_retries:
                        await asyncio.sleep(delay)
                except ForexAISystemError:
                    raise
            raise last_exception or RuntimeError(f"Unexpected retry failure in {func.__name__}")
        return wrapper  # type: ignore
    return decorator
