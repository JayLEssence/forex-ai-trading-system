from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from forex_ai_system.database.base import Base

if TYPE_CHECKING:
    from forex_ai_system.database.models.user import User


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    user_id: Mapped[int] = mapped_column(index=True, nullable=False)
    telegram_chat_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    session_data: Mapped[str | None] = mapped_column(Text, nullable=True)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    messages: Mapped[list[ChatMessage]] = relationship(back_populates="session", cascade="all, delete-orphan")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_sessions.id"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    message_type: Mapped[str] = mapped_column(String(50), default="text", nullable=False)

    # Metadata
    intent: Mapped[str | None] = mapped_column(String(50), nullable=True)
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    tokens_used: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Related entities
    symbol: Mapped[str | None] = mapped_column(String(20), nullable=True)
    trade_id: Mapped[int | None] = mapped_column(nullable=True)
    signal_id: Mapped[int | None] = mapped_column(nullable=True)

    # Raw data
    raw_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped[User] = relationship(back_populates="chat_messages")
    session: Mapped[ChatSession] = relationship(back_populates="messages")
