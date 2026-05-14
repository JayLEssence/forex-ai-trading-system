from __future__ import annotations

from typing import Any

from sqlalchemy import select, update

from forex_ai_system.database.models.account import Account, AccountStatus, AccountType
from forex_ai_system.database.repositories.base import BaseRepository


class AccountRepository(BaseRepository):
    async def create_account(
        self,
        user_id: int,
        account_number: str,
        broker: str,
        account_type: AccountType = AccountType.DEMO,
        currency: str = "USD",
        leverage: int = 30,
        balance: float = 10000.0,
    ) -> Account:
        account = Account(
            user_id=user_id,
            account_number=account_number,
            broker=broker,
            account_type=account_type,
            currency=currency,
            leverage=leverage,
            balance=balance,
            equity=balance,
            free_margin=balance,
            margin_level=100.0,
            status=AccountStatus.ACTIVE,
        )
        return await self.create(account)

    async def get_by_user(self, user_id: int) -> list[Account]:
        result = await self.get_multi(Account, filters={"user_id": user_id})
        return list(result)

    async def get_by_number(self, account_number: str) -> Account | None:
        stmt = select(Account).where(Account.account_number == account_number)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_balance(
        self, account_id: int, balance: float, equity: float | None = None
    ) -> Account | None:
        data: dict[str, Any] = {"balance": balance}
        if equity is not None:
            data["equity"] = equity
            data["free_margin"] = equity
        stmt = (
            update(Account)
            .where(Account.id == account_id)
            .values(**data)
        )
        await self.session.execute(stmt)
        await self.session.flush()
        return await self.get(Account, account_id)

    async def update_mt5_sync(
        self, account_id: int, mt5_data: dict[str, Any]
    ) -> Account | None:
        from datetime import datetime
        data = {
            "balance": mt5_data.get("balance", 0),
            "equity": mt5_data.get("equity", 0),
            "margin": mt5_data.get("margin", 0),
            "free_margin": mt5_data.get("free_margin", 0),
            "margin_level": mt5_data.get("margin_level", 0),
            "profit": mt5_data.get("profit", 0),
            "last_sync_at": datetime.now(),
        }
        stmt = (
            update(Account)
            .where(Account.id == account_id)
            .values(**data)
        )
        await self.session.execute(stmt)
        await self.session.flush()
        return await self.get(Account, account_id)

    async def get_total_balance(self, user_id: int) -> float:
        accounts = await self.get_by_user(user_id)
        return sum(a.balance for a in accounts)

    async def get_active_accounts(self) -> list[Account]:
        result = await self.get_multi(
            Account, filters={"status": AccountStatus.ACTIVE}
        )
        return list(result)
