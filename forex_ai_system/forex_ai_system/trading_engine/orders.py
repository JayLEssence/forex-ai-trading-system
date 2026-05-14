from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from loguru import logger


@dataclass
class Order:
    symbol: str
    direction: str
    volume: float
    order_type: str = "market"
    price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    comment: str = ""
    magic_number: int = 123456
    deviation: int = 20
    status: str = "pending"
    ticket: int | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    executed_at: datetime | None = None
    error_message: str | None = None


class OrderManager:
    def __init__(self):
        self.pending_orders: list[Order] = []
        self.order_history: list[Order] = []

    def create_order(self, **kwargs) -> Order:
        order = Order(**kwargs)
        self.pending_orders.append(order)
        logger.info(f"Order created: {order.direction} {order.symbol} vol={order.volume}")
        return order

    def cancel_order(self, ticket: int) -> bool:
        for order in self.pending_orders:
            if order.ticket == ticket:
                order.status = "cancelled"
                self.pending_orders.remove(order)
                self.order_history.append(order)
                return True
        return False

    def get_pending_orders(self) -> list[Order]:
        return self.pending_orders

    def get_order_history(self, limit: int = 50) -> list[Order]:
        return self.order_history[-limit:]

    def get_order_by_ticket(self, ticket: int) -> Order | None:
        for order in self.pending_orders + self.order_history:
            if order.ticket == ticket:
                return order
        return None
