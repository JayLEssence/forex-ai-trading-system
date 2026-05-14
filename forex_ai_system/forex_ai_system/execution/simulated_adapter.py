from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.execution.broker_interface import (
    BrokerInterface,
    OrderDirection,
    OrderRequest,
    OrderResult,
)


class SimulatedBrokerAdapter(BrokerInterface):
    def __init__(
        self,
        initial_balance: float = 10000.0,
        slippage_pips: float = 1.0,
        latency_ms: float = 50.0,
        fill_probability: float = 0.95,
    ):
        self._balance = initial_balance
        self._equity = initial_balance
        self._slippage_pips = slippage_pips
        self._latency_ms = latency_ms
        self._fill_probability = fill_probability
        self._positions: list[dict[str, Any]] = []
        self._connected = True
        self._connected_since = datetime.now(UTC)
        self._next_ticket = 1000000
        self._trade_history: list[dict[str, Any]] = []

    @property
    def name(self) -> str:
        return "simulated"

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self) -> bool:
        self._connected = True
        self._connected_since = datetime.now(UTC)
        logger.info("Simulated broker connected")
        return True

    async def disconnect(self) -> bool:
        self._connected = False
        self._connected_since = None
        logger.info("Simulated broker disconnected")
        return True

    async def _simulate_latency(self) -> None:
        if self._latency_ms > 0:
            import asyncio

            jitter = random.uniform(-self._latency_ms * 0.2, self._latency_ms * 0.2)
            total_ms = max(1, self._latency_ms + jitter)
            await asyncio.sleep(total_ms / 1000.0)

    async def _get_simulated_price(
        self, symbol: str, direction: OrderDirection
    ) -> float:
        base_price = self._get_base_price(symbol)
        pip_size = self._get_pip_size(symbol)
        slippage = self._slippage_pips * pip_size * random.uniform(0, 1)

        if direction == OrderDirection.BUY:
            return round(base_price + slippage, 5)
        return round(base_price - slippage, 5)

    def _get_base_price(self, symbol: str) -> float:
        base_prices = {
            "EURUSD": 1.0850,
            "GBPUSD": 1.2650,
            "USDJPY": 150.50,
            "USDCHF": 0.8850,
            "AUDUSD": 0.6550,
            "USDCAD": 1.3600,
            "NZDUSD": 0.6000,
            "EURGBP": 0.8570,
            "EURJPY": 163.50,
            "GBPJPY": 190.50,
        }
        return base_prices.get(symbol.upper(), 100.00)

    def _get_pip_size(self, symbol: str) -> float:
        jpy_pairs = {"USDJPY", "EURJPY", "GBPJPY", "AUDJPY", "CHFJPY", "NZDJPY"}
        return 0.01 if symbol.upper() in jpy_pairs else 0.0001

    async def place_order(self, request: OrderRequest) -> OrderResult:
        await self._simulate_latency()

        if random.random() > self._fill_probability:
            logger.warning(f"Simulated fill failed for {request.symbol}")
            return OrderResult(
                success=False,
                message="Simulated order not filled (probability miss)",
                error="no_fill",
            )

        price = await self._get_simulated_price(request.symbol, request.direction)
        ticket = self._next_ticket
        self._next_ticket += 1

        position = {
            "ticket": ticket,
            "symbol": request.symbol,
            "direction": request.direction.value,
            "volume": request.volume,
            "entry_price": price,
            "current_price": price,
            "stop_loss": request.stop_loss,
            "take_profit": request.take_profit,
            "profit": 0.0,
            "swap": 0.0,
            "commission": -0.5,
            "open_time": datetime.now(UTC).isoformat(),
            "magic": request.magic_number,
            "comment": request.comment or "Simulated",
        }
        self._positions.append(position)

        logger.info(
            f"SIMULATED: {request.direction.value.upper()} "
            f"{request.volume} {request.symbol} @ {price} (ticket={ticket})"
        )

        return OrderResult(
            success=True,
            ticket=ticket,
            price=price,
            volume=request.volume,
            message=f"SIMULATED: {request.direction.value.upper()} {request.symbol} at {price}",
            latency_ms=self._latency_ms,
            slippage=abs(price - self._get_base_price(request.symbol)),
            broker_order_id=str(ticket),
        )

    async def close_order(self, ticket: int) -> OrderResult:
        await self._simulate_latency()

        for i, pos in enumerate(self._positions):
            if pos["ticket"] == ticket:
                close_price = self._get_base_price(pos["symbol"])
                pnl = self._calculate_pnl(pos, close_price)
                self._balance += pnl
                self._trade_history.append({**pos, "exit_price": close_price, "pnl": pnl})
                removed = self._positions.pop(i)

                logger.info(
                    f"SIMULATED CLOSE: ticket={ticket} {removed['symbol']} PnL={pnl:.2f}"
                )
                return OrderResult(
                    success=True,
                    ticket=ticket,
                    price=close_price,
                    message=f"SIMULATED CLOSE: ticket={ticket} PnL={pnl:.2f}",
                    latency_ms=self._latency_ms,
                )

        return OrderResult(
            success=False,
            message=f"Position {ticket} not found",
            error="position_not_found",
        )

    async def modify_order(
        self, ticket: int, stop_loss: float | None = None, take_profit: float | None = None
    ) -> OrderResult:
        await self._simulate_latency()

        for pos in self._positions:
            if pos["ticket"] == ticket:
                if stop_loss is not None:
                    pos["stop_loss"] = stop_loss
                if take_profit is not None:
                    pos["take_profit"] = take_profit
                return OrderResult(
                    success=True,
                    ticket=ticket,
                    message=f"SIMULATED MODIFY: ticket={ticket}",
                )

        return OrderResult(
            success=False,
            message=f"Position {ticket} not found",
            error="position_not_found",
        )

    async def get_positions(self) -> list[dict[str, Any]]:
        for pos in self._positions:
            base = self._get_base_price(pos["symbol"])
            pos["current_price"] = base
            pos["profit"] = self._calculate_pnl(pos, base)
        return self._positions

    async def get_balance(self) -> float:
        total_pnl = 0.0
        for pos in self._positions:
            base = self._get_base_price(pos["symbol"])
            total_pnl += self._calculate_pnl(pos, base)
        return round(self._balance + total_pnl, 2)

    async def check_connection_health(self) -> dict[str, Any]:
        return {
            "connected": True,
            "latency_ms": self._latency_ms,
            "balance": self._balance,
            "positions_count": len(self._positions),
            "type": "simulated",
        }

    async def close_all_positions(self) -> list[OrderResult]:
        results: list[OrderResult] = []
        tickets = [p["ticket"] for p in self._positions]
        for ticket in tickets:
            result = await self.close_order(ticket)
            results.append(result)
        return results

    def _calculate_pnl(self, position: dict[str, Any], current_price: float) -> float:
        entry = position["entry_price"]
        volume = position["volume"]
        is_buy = position["direction"] in ("buy", OrderDirection.BUY.value)

        if is_buy:
            return (current_price - entry) * volume * 100000
        return (entry - current_price) * volume * 100000
