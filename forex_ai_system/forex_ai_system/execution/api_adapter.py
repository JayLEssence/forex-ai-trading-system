from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import aiohttp
from loguru import logger

from forex_ai_system.execution.broker_interface import (
    BrokerInterface,
    OrderDirection,
    OrderRequest,
    OrderResult,
)


class APIExchangeAdapter(BrokerInterface):
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str = "",
        api_secret: str = "",
        timeout: int = 30,
    ):
        self._name = name
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._api_secret = api_secret
        self._timeout = timeout
        self._connected = False
        self._session: aiohttp.ClientSession | None = None
        self._connected_since: datetime | None = None

    @property
    def name(self) -> str:
        return self._name

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self) -> bool:
        try:
            self._session = aiohttp.ClientSession(
                headers={"X-API-Key": self._api_key} if self._api_key else {},
                timeout=aiohttp.ClientTimeout(total=self._timeout),
            )
            health = await self.check_connection_health()
            self._connected = health.get("connected", False)
            if self._connected:
                self._connected_since = datetime.now(UTC)
                logger.info(f"Connected to {self._name} exchange: {self._base_url}")
            return self._connected
        except Exception as e:
            logger.error(f"Failed to connect to {self._name}: {e}")
            self._connected = False
            return False

    async def disconnect(self) -> bool:
        if self._session:
            await self._session.close()
            self._session = None
        self._connected = False
        self._connected_since = None
        logger.info(f"Disconnected from {self._name}")
        return True

    async def place_order(self, request: OrderRequest) -> OrderResult:
        if not self._connected or not self._session:
            return OrderResult(
                success=False, message=f"{self._name} not connected", error="not_connected"
            )

        try:
            payload = {
                "symbol": request.symbol,
                "side": "buy"             if request.direction in (
                OrderDirection.BUY,
                OrderDirection.BUY_LIMIT,
                OrderDirection.BUY_STOP,
            )
            else "sell",
                "type": request.order_type.value.upper(),
                "quantity": request.volume,
                "price": request.price,
                "stopLoss": request.stop_loss,
                "takeProfit": request.take_profit,
            }

            async with self._session.post(
                f"{self._base_url}/orders", json=payload
            ) as resp:
                if resp.status >= 400:
                    text = await resp.text()
                    return OrderResult(
                        success=False,
                        message=f"API order failed: {text}",
                        error=f"http_{resp.status}",
                    )
                data = await resp.json()

            return OrderResult(
                success=True,
                ticket=data.get("orderId", 0),
                price=float(data.get("price", 0)),
                volume=float(data.get("executedQty", request.volume)),
                message=f"Order placed on {self._name}",
                broker_order_id=str(data.get("orderId", "")),
            )

        except Exception as e:
            logger.error(f"{self._name} place_order error: {e}")
            return OrderResult(
                success=False, message=str(e), error="api_error"
            )

    async def close_order(self, ticket: int) -> OrderResult:
        if not self._connected or not self._session:
            return OrderResult(
                success=False, message=f"{self._name} not connected", error="not_connected"
            )

        try:
            async with self._session.delete(
                f"{self._base_url}/orders/{ticket}"
            ) as resp:
                if resp.status >= 400:
                    text = await resp.text()
                    return OrderResult(
                        success=False,
                        message=f"Close failed: {text}",
                        error=f"http_{resp.status}",
                    )
            return OrderResult(
                success=True, ticket=ticket, message=f"Order {ticket} closed via {self._name}"
            )
        except Exception as e:
            return OrderResult(
                success=False, message=str(e), error="close_error"
            )

    async def modify_order(
        self, ticket: int, stop_loss: float | None = None, take_profit: float | None = None
    ) -> OrderResult:
        if not self._connected or not self._session:
            return OrderResult(
                success=False, message=f"{self._name} not connected", error="not_connected"
            )

        try:
            payload: dict[str, Any] = {}
            if stop_loss is not None:
                payload["stopLoss"] = stop_loss
            if take_profit is not None:
                payload["takeProfit"] = take_profit

            async with self._session.patch(
                f"{self._base_url}/orders/{ticket}", json=payload
            ) as resp:
                if resp.status >= 400:
                    text = await resp.text()
                    return OrderResult(
                        success=False,
                        message=f"Modify failed: {text}",
                        error=f"http_{resp.status}",
                    )
            return OrderResult(
                success=True, ticket=ticket, message=f"Order {ticket} modified on {self._name}"
            )
        except Exception as e:
            return OrderResult(
                success=False, message=str(e), error="modify_error"
            )

    async def get_positions(self) -> list[dict[str, Any]]:
        if not self._connected or not self._session:
            return []

        try:
            async with self._session.get(f"{self._base_url}/positions") as resp:
                if resp.status >= 400:
                    return []
                data = await resp.json()
                return data if isinstance(data, list) else data.get("positions", [])
        except Exception:
            return []

    async def get_balance(self) -> float:
        if not self._connected or not self._session:
            return 0.0

        try:
            async with self._session.get(f"{self._base_url}/account") as resp:
                if resp.status >= 400:
                    return 0.0
                data = await resp.json()
                return float(data.get("balance", data.get("totalWalletBalance", 0)))
        except Exception:
            return 0.0

    async def check_connection_health(self) -> dict[str, Any]:
        if not self._session:
            return {"connected": False, "error": "no_session"}

        try:
            import time

            start = time.monotonic()
            async with self._session.get(
                f"{self._base_url}/health",
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                elapsed = (time.monotonic() - start) * 1000
                return {
                    "connected": resp.status < 500,
                    "latency_ms": round(elapsed, 1),
                    "status_code": resp.status,
                }
        except Exception as e:
            return {"connected": False, "error": str(e)}

    async def close_all_positions(self) -> list[OrderResult]:
        positions = await self.get_positions()
        results: list[OrderResult] = []
        for pos in positions:
            ticket = pos.get("ticket") or pos.get("positionId")
            if ticket:
                result = await self.close_order(int(ticket))
                results.append(result)
        return results
