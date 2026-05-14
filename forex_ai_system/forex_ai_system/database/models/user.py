from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forex_ai_system.database.base import Base

if TYPE_CHECKING:
    from forex_ai_system.database.models.account import Account
    from forex_ai_system.database.models.alert import Alert
    from forex_ai_system.database.models.chat import ChatMessage
    from forex_ai_system.database.models.signal import Signal
    from forex_ai_system.database.models.trade import Trade


class UserRole(enum.StrEnum):
    ADMIN = "admin"
    TRADER = "trader"
    ANALYST = "analyst"
    VIEWER = "viewer"
    API = "api"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("daily_risk_limit >= 0", name="ck_users_daily_risk_limit_non_negative"),
        CheckConstraint("max_open_trades > 0", name="ck_users_max_open_trades_positive"),
        CheckConstraint("length(username) >= 3", name="ck_users_username_min_length"),
    )

    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.VIEWER, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    telegram_id: Mapped[int | None] = mapped_column(nullable=True, unique=True)
    telegram_username: Mapped[str | None] = mapped_column(String(50), nullable=True)
    api_key: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    two_factor_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    two_factor_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    failed_login_attempts: Mapped[int] = mapped_column(default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    preferences: Mapped[str | None] = mapped_column(Text, nullable=True)
    daily_risk_limit: Mapped[float] = mapped_column(default=10.0, nullable=False)
    max_open_trades: Mapped[int] = mapped_column(default=10, nullable=False)
    default_leverage: Mapped[int] = mapped_column(default=30, nullable=False)

    sessions: Mapped[list[UserSession]] = relationship(back_populates="user", cascade="all, delete-orphan")
    accounts: Mapped[list[Account]] = relationship(back_populates="user", cascade="all, delete-orphan")
    trades: Mapped[list[Trade]] = relationship(back_populates="user", cascade="all, delete-orphan")
    signals: Mapped[list[Signal]] = relationship(back_populates="user", cascade="all, delete-orphan")
    alerts: Mapped[list[Alert]] = relationship(back_populates="user", cascade="all, delete-orphan")
    chat_messages: Mapped[list[ChatMessage]] = relationship(back_populates="user", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<User(id={self.id}, username={self.username}, role={self.role})>"


class UserSession(Base):
    __tablename__ = "user_sessions"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    session_token: Mapped[str] = mapped_column(String(512), unique=True, nullable=False, index=True)
    refresh_token: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    device_info: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(back_populates="sessions")
