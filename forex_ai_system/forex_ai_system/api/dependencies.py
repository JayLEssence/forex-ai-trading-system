from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from loguru import logger

from forex_ai_system.security import verify_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


async def get_optional_user(token: str = Depends(oauth2_scheme)) -> dict[str, Any]:
    if token is None:
        return {"id": 0, "role": "anonymous"}
    try:
        return verify_token(token)
    except Exception as e:
        logger.warning(f"Token verification failed: {e}")
        return {"id": 0, "role": "anonymous"}


async def require_admin(user: dict[str, Any] = Depends(get_optional_user)):
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return user


async def require_trader(user: dict[str, Any] = Depends(get_optional_user)):
    if user.get("role") not in ("admin", "trader"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Trader privileges required",
        )
    return user


async def get_db_session():
    from forex_ai_system.database.session import get_async_session
    async for session in get_async_session():
        yield session
