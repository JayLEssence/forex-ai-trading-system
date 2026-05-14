from __future__ import annotations

import asyncio
import hashlib
import time
from collections import defaultdict
from collections.abc import Callable

from fastapi import HTTPException, Request, status
from loguru import logger


class RateLimiter:
    def __init__(self, max_requests: int = 60, period_seconds: int = 60):
        self.max_requests = max_requests
        self.period_seconds = period_seconds
        self._buckets: dict[str, list[float]] = defaultdict(list)
        self._lock = asyncio.Lock()

    def _get_client_key(self, request: Request) -> str:
        client_ip = request.client.host if request.client else "unknown"
        path = request.url.path
        key = f"{client_ip}:{path}"
        return hashlib.sha256(key.encode()).hexdigest()

    async def is_rate_limited(self, request: Request) -> tuple[bool, int]:
        key = self._get_client_key(request)
        now = time.time()

        async with self._lock:
            self._buckets[key] = [
                t for t in self._buckets[key]
                if now - t < self.period_seconds
            ]

            if len(self._buckets[key]) >= self.max_requests:
                retry_after = int(self._buckets[key][0] + self.period_seconds - now)
                return True, max(1, retry_after)

            self._buckets[key].append(now)
            return False, 0

    async def __call__(self, request: Request):
        is_limited, retry_after = await self.is_rate_limited(request)
        if is_limited:
            logger.warning(f"Rate limit exceeded for {request.client.host if request.client else 'unknown'}")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded. Retry after {retry_after} seconds",
                headers={"Retry-After": str(retry_after)},
            )


rate_limit = RateLimiter()


async def rate_limit_middleware(request: Request, call_next: Callable):
    if request.url.path.startswith("/api/"):
        await rate_limit(request)
    return await call_next(request)
