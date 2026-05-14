from __future__ import annotations

from collections.abc import Sequence
from typing import Any, TypeVar

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from forex_ai_system.database.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, model: ModelT) -> ModelT:
        self.session.add(model)
        await self.session.flush()
        await self.session.refresh(model)
        return model

    async def get(self, model_class: type[ModelT], id: int) -> ModelT | None:
        stmt = select(model_class).where(model_class.id == id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_multi(
        self,
        model_class: type[ModelT],
        skip: int = 0,
        limit: int = 100,
        order_by: str | None = None,
        filters: dict[str, Any] | None = None,
    ) -> Sequence[ModelT]:
        stmt = select(model_class).offset(skip).limit(limit)
        if filters:
            for field, value in filters.items():
                if hasattr(model_class, field):
                    stmt = stmt.where(getattr(model_class, field) == value)
        if order_by:
            if hasattr(model_class, order_by):
                stmt = stmt.order_by(getattr(model_class, order_by))
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def update(self, model: ModelT, data: dict[str, Any]) -> ModelT:
        for key, value in data.items():
            if hasattr(model, key):
                setattr(model, key, value)
        await self.session.flush()
        await self.session.refresh(model)
        return model

    async def delete(self, model: ModelT) -> None:
        await self.session.delete(model)
        await self.session.flush()

    async def delete_by_id(self, model_class: type[ModelT], id: int) -> bool:
        stmt = delete(model_class).where(model_class.id == id)
        result = await self.session.execute(stmt)
        return result.rowcount > 0

    async def count(
        self, model_class: type[ModelT], filters: dict[str, Any] | None = None
    ) -> int:
        from sqlalchemy.functions import count
        stmt = select(count(model_class.id))
        if filters:
            for field, value in filters.items():
                if hasattr(model_class, field):
                    stmt = stmt.where(getattr(model_class, field) == value)
        result = await self.session.execute(stmt)
        return result.scalar() or 0

    async def exists(self, model_class: type[ModelT], id: int) -> bool:
        stmt = select(model_class.id).where(model_class.id == id).limit(1)
        result = await self.session.execute(stmt)
        return result.scalar() is not None
