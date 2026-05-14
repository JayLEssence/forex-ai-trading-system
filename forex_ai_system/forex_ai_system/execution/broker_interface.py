from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"


class OrderDirection(StrEnum):
    BUY = "buy"
    SELL = "sell"
    BUY_LIMIT = "buy_limit"
    SELL_LIMIT = "sell_limit"
    BUY_STOP = "buy_stop"
    SELL_STOP = "sell_stop"


@dataclass
class OrderRequest:
    symbol: str
    direction: OrderDirection
    volume: float
    order_type: OrderType = OrderType.MARKET
    price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    comment: str = ""
    magic_number: int = 123456
    deviation: int = 20
    expiration: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "direction": self.direction.value,
            "volume": self.volume,
            "order_type": self.order_type.value,
            "price": self.price,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "comment": self.comment,
            "magic_number": self.magic_number,
            "deviation": self.deviation,
            "expiration": self.expiration.isoformat() if self.expiration else None,
        }


@dataclass
class OrderResult:
    success: bool
    ticket: int | None = None
    price: float | None = None
    volume: float | None = None
    message: str = ""
    error: str | None = None
    latency_ms: float = 0.0
    slippage: float = 0.0
    broker_order_id: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "ticket": self.ticket,
            "price": self.price,
            "volume": self.volume,
            "message": self.message,
            "error": self.error,
            "latency_ms": self.latency_ms,
            "slippage": self.slippage,
            "broker_order_id": self.broker_order_id,
            "timestamp": self.timestamp.isoformat(),
        }


class BrokerInterface(ABC):

    @abstractmethod
    async def place_order(self, request: OrderRequest) -> OrderResult:
        ...

    @abstractmethod
    async def close_order(self, ticket: int) -> OrderResult:
        ...

    @abstractmethod
    async def modify_order(
        self, ticket: int, stop_loss: float | None = None, take_profit: float | None = None
    ) -> OrderResult:
        ...

    @abstractmethod
    async def get_positions(self) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    async def get_balance(self) -> float:
        ...

    @abstractmethod
    async def check_connection_health(self) -> dict[str, Any]:
        ...

    @abstractmethod
    async def close_all_positions(self) -> list[OrderResult]:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        ...

    @abstractmethod
    async def connect(self) -> bool:
        ...

    @abstractmethod
    async def disconnect(self) -> bool:
        ...
