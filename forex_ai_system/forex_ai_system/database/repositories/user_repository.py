from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select, update

from forex_ai_system.database.models.user import User, UserRole, UserSession
from forex_ai_system.database.repositories.base import BaseRepository


class UserRepository(BaseRepository):
    async def create_user(
        self,
        username: str,
        email: str,
        password_hash: str,
        role: UserRole = UserRole.VIEWER,
    ) -> User:
        user = User(
            username=username,
            email=email,
            password_hash=password_hash,
            role=role,
        )
        return await self.create(user)

    async def get_by_username(self, username: str) -> User | None:
        stmt = select(User).where(User.username == username)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        stmt = select(User).where(User.telegram_id == telegram_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def record_login(self, user_id: int, ip_address: str | None = None):
        stmt = (
            update(User)
            .where(User.id == user_id)
            .values(
                last_login_at=datetime.now(),
                last_login_ip=ip_address or "",
                failed_login_attempts=0,
            )
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def record_failed_login(self, username: str) -> dict[str, Any]:
        user = await self.get_by_username(username)
        if user is None:
            return {"locked": False}
        attempts = user.failed_login_attempts + 1
        locked = attempts >= 5
        data: dict[str, Any] = {"failed_login_attempts": attempts}
        if locked:
            data["locked_until"] = datetime.now()
        stmt = update(User).where(User.id == user.id).values(**data)
        await self.session.execute(stmt)
        await self.session.flush()
        return {"locked": locked, "attempts": attempts}

    async def update_api_key(self, user_id: int, api_key: str) -> User | None:
        stmt = (
            update(User)
            .where(User.id == user_id)
            .values(api_key=api_key)
        )
        await self.session.execute(stmt)
        await self.session.flush()
        return await self.get(User, user_id)

    async def get_active_users(self) -> list[User]:
        result = await self.get_multi(User, filters={"is_active": True})
        return list(result)

    async def create_session(
        self,
        user_id: int,
        session_token: str,
        refresh_token: str,
        ip_address: str | None = None,
        expires_at: datetime | None = None,
    ) -> UserSession:
        from datetime import timedelta
        session = UserSession(
            user_id=user_id,
            session_token=session_token,
            refresh_token=refresh_token,
            ip_address=ip_address,
            expires_at=expires_at or datetime.now() + timedelta(days=7),
        )
        self.session.add(session)
        await self.session.flush()
        await self.session.refresh(session)
        return session

    async def get_session(self, session_token: str) -> UserSession | None:
        stmt = select(UserSession).where(UserSession.session_token == session_token)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def invalidate_session(self, session_token: str):
        stmt = (
            update(UserSession)
            .where(UserSession.session_token == session_token)
            .values(is_active=False)
        )
        await self.session.execute(stmt)
        await self.session.flush()
