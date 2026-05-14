from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings
from forex_ai_system.execution.broker_interface import (
    BrokerInterface,
    OrderDirection,
    OrderRequest,
    OrderResult,
    OrderType,
)

settings = get_settings()

MT5_AVAILABLE = False
try:
    import MetaTrader5 as _mt5
    MT5_AVAILABLE = True
except ImportError:
    pass


_ORDER_TYPE_MAP: dict[tuple[OrderType, OrderDirection], int] = {}
_FILLING_MAP: dict[str, int] = {}


class MT5BrokerAdapter(BrokerInterface):
    def __init__(
        self,
        server: str | None = None,
        login: int | None = None,
        password: str | None = None,
        timeout_ms: int = 60000,
        max_retries: int = 3,
    ):
        self._server = server or settings.mt5_server
        self._login = login or settings.mt5_account
        self._password = password or settings.mt5_password
        self._timeout_ms = timeout_ms
        self._max_retries = max_retries
        self._connected = False
        self._connected_since: datetime | None = None

    @property
    def name(self) -> str:
        return "mt5"

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self) -> bool:
        if not MT5_AVAILABLE:
            logger.warning("MetaTrader5 package not installed. Cannot connect to MT5.")
            self._connected = False
            return False

        def _init() -> bool:
            if not _mt5.initialize(
                server=self._server,
                login=self._login,
                password=self._password,
                timeout=self._timeout_ms,
            ):
                error = _mt5.last_error()
                logger.error(f"MT5 initialize failed: {error}")
                return False
            return True

        result = await asyncio.to_thread(_init)
        if result:
            self._connected = True
            self._connected_since = datetime.now(UTC)
            logger.info(f"Connected to MT5: {self._server}")
        return result

    async def disconnect(self) -> bool:
        if not MT5_AVAILABLE or not self._connected:
            self._connected = False
            return True

        def _shutdown() -> bool:
            return _mt5.shutdown()

        result = await asyncio.to_thread(_shutdown)
        self._connected = False
        self._connected_since = None
        logger.info("Disconnected from MT5")
        return result

    async def place_order(self, request: OrderRequest) -> OrderResult:
        if not self._connected:
            return OrderResult(
                success=False, message="MT5 not connected", error="not_connected"
            )
        if not MT5_AVAILABLE:
            return OrderResult(
                success=False,
                message="MetaTrader5 package not installed",
                error="package_missing",
            )

        try:
            symbol_info = await asyncio.to_thread(
                lambda: _mt5.symbol_info(request.symbol)
            )
            if symbol_info is None:
                _mt5.symbol_select(request.symbol, True)
                symbol_info = await asyncio.to_thread(
                    lambda: _mt5.symbol_info(request.symbol)
                )
            if symbol_info is None:
                return OrderResult(
                    success=False,
                    message=f"Symbol {request.symbol} not found",
                    error="symbol_not_found",
                )

            price = request.price
            if request.order_type == OrderType.MARKET:
                tick = await asyncio.to_thread(lambda: _mt5.symbol_info_tick(request.symbol))
                if tick is None:
                    return OrderResult(
                        success=False,
                        message="Cannot get market price",
                        error="no_tick",
                    )
                if request.direction == OrderDirection.BUY:
                    price = tick.ask
                else:
                    price = tick.bid

            order_type_mt5 = self._resolve_order_type(request)
            request_mt5 = self._build_mt5_request(
                request, order_type_mt5, price, symbol_info
            )
            result = await asyncio.to_thread(lambda: _mt5.order_send(request_mt5))

            if result is None:
                return OrderResult(
                    success=False,
                    message="MT5 order_send returned None",
                    error="mt5_error",
                )

            if result.retcode != _mt5.TRADE_RETCODE_DONE:
                error_msg = f"MT5 error {result.retcode}: {result.comment}"
                logger.warning(f"Order failed: {error_msg}")
                return OrderResult(
                    success=False,
                    message=error_msg,
                    error=f"mt5_retcode_{result.retcode}",
                )

            return OrderResult(
                success=True,
                ticket=result.order,
                price=result.price,
                volume=result.volume,
                message=f"Order {result.order} executed",
                broker_order_id=str(result.order),
            )

        except Exception as e:
            logger.error(f"MT5 place_order error: {e}")
            return OrderResult(
                success=False, message=str(e), error="execution_error"
            )

    async def close_order(self, ticket: int) -> OrderResult:
        if not self._connected:
            return OrderResult(success=False, message="MT5 not connected", error="not_connected")
        if not MT5_AVAILABLE:
            return OrderResult(
                success=False, message="MetaTrader5 not installed", error="package_missing"
            )

        try:
            position = await asyncio.to_thread(
                lambda: _mt5.positions_get(ticket=ticket)
            )
            if position is None or len(position) == 0:
                return OrderResult(
                    success=False,
                    message=f"Position {ticket} not found",
                    error="position_not_found",
                )

            pos = position[0]
            close_request = {
                "action": _mt5.TRADE_ACTION_DEAL,
                "position": ticket,
                "symbol": pos.symbol,
                "volume": pos.volume,
                "type": _mt5.ORDER_TYPE_SELL if pos.type == 0 else _mt5.ORDER_TYPE_BUY,
                "price": _mt5.symbol_info_tick(pos.symbol).bid
                if pos.type == 0
                else _mt5.symbol_info_tick(pos.symbol).ask,
                "deviation": 20,
                "magic": 123456,
                "comment": "close_by_ai",
            }
            result = await asyncio.to_thread(lambda: _mt5.order_send(close_request))

            if result is None or result.retcode != _mt5.TRADE_RETCODE_DONE:
                error_msg = result.comment if result else "unknown"
                return OrderResult(
                    success=False,
                    message=f"Close failed: {error_msg}",
                    error="close_failed",
                )

            return OrderResult(
                success=True,
                ticket=ticket,
                price=result.price,
                message=f"Position {ticket} closed",
            )

        except Exception as e:
            logger.error(f"MT5 close_order error: {e}")
            return OrderResult(
                success=False, message=str(e), error="close_error"
            )

    async def modify_order(
        self, ticket: int, stop_loss: float | None = None, take_profit: float | None = None
    ) -> OrderResult:
        if not self._connected:
            return OrderResult(success=False, message="MT5 not connected", error="not_connected")
        if not MT5_AVAILABLE:
            return OrderResult(
                success=False, message="MetaTrader5 not installed", error="package_missing"
            )

        try:
            position = await asyncio.to_thread(
                lambda: _mt5.positions_get(ticket=ticket)
            )
            if position is None or len(position) == 0:
                return OrderResult(
                    success=False,
                    message=f"Position {ticket} not found",
                    error="position_not_found",
                )

            pos = position[0]
            modify_request = {
                "action": _mt5.TRADE_ACTION_SLTP,
                "position": ticket,
                "symbol": pos.symbol,
                "sl": stop_loss if stop_loss is not None else pos.sl,
                "tp": take_profit if take_profit is not None else pos.tp,
            }
            result = await asyncio.to_thread(lambda: _mt5.order_send(modify_request))

            if result is None or result.retcode != _mt5.TRADE_RETCODE_DONE:
                error_msg = result.comment if result else "unknown"
                return OrderResult(
                    success=False,
                    message=f"Modify failed: {error_msg}",
                    error="modify_failed",
                )

            return OrderResult(
                success=True,
                ticket=ticket,
                message=f"Position {ticket} modified",
            )

        except Exception as e:
            logger.error(f"MT5 modify_order error: {e}")
            return OrderResult(
                success=False, message=str(e), error="modify_error"
            )

    async def get_positions(self) -> list[dict[str, Any]]:
        if not self._connected or not MT5_AVAILABLE:
            return []

        try:
            positions = await asyncio.to_thread(_mt5.positions_get)
            if positions is None:
                return []

            return [
                {
                    "ticket": p.ticket,
                    "symbol": p.symbol,
                    "direction": "buy" if p.type == 0 else "sell",
                    "volume": p.volume,
                    "entry_price": p.price_open,
                    "current_price": p.price_current,
                    "stop_loss": p.sl,
                    "take_profit": p.tp,
                    "profit": p.profit,
                    "swap": p.swap,
                    "commission": p.commission,
                    "open_time": datetime.fromtimestamp(p.time).isoformat(),
                    "magic": p.magic,
                    "comment": p.comment,
                }
                for p in positions
            ]
        except Exception as e:
            logger.error(f"MT5 get_positions error: {e}")
            return []

    async def get_balance(self) -> float:
        if not self._connected or not MT5_AVAILABLE:
            return 0.0

        try:
            info = await asyncio.to_thread(_mt5.account_info)
            if info is None:
                return 0.0
            return info.balance
        except Exception:
            return 0.0

    async def check_connection_health(self) -> dict[str, Any]:
        if not MT5_AVAILABLE:
            return {
                "connected": False,
                "latency_ms": 0,
                "error": "package_not_installed",
            }

        try:
            import time

            start = time.monotonic()
            info = await asyncio.to_thread(_mt5.account_info)
            elapsed = (time.monotonic() - start) * 1000

            if info is not None:
                return {
                    "connected": True,
                    "latency_ms": round(elapsed, 1),
                    "server": info.server,
                    "company": info.company,
                    "currency": info.currency,
                    "balance": info.balance,
                    "equity": info.equity,
                    "margin_free": info.margin_free,
                    "leverage": info.leverage,
                }
            return {
                "connected": False,
                "latency_ms": round(elapsed, 1),
                "error": "account_info_failed",
            }
        except Exception as e:
            return {
                "connected": False,
                "latency_ms": 0,
                "error": str(e),
            }

    async def close_all_positions(self) -> list[OrderResult]:
        positions = await self.get_positions()
        results: list[OrderResult] = []
        for pos in positions:
            result = await self.close_order(pos["ticket"])
            results.append(result)
        return results

    def _resolve_order_type(self, request: OrderRequest) -> int:
        if not MT5_AVAILABLE:
            return 0
        if request.order_type == OrderType.MARKET:
            return (
                _mt5.ORDER_TYPE_BUY
                if request.direction == OrderDirection.BUY
                else _mt5.ORDER_TYPE_SELL
            )
        if request.order_type == OrderType.LIMIT:
            return (
                _mt5.ORDER_TYPE_BUY_LIMIT
                if request.direction in (OrderDirection.BUY, OrderDirection.BUY_LIMIT)
                else _mt5.ORDER_TYPE_SELL_LIMIT
            )
        if request.order_type == OrderType.STOP:
            return (
                _mt5.ORDER_TYPE_BUY_STOP
                if request.direction in (OrderDirection.BUY, OrderDirection.BUY_STOP)
                else _mt5.ORDER_TYPE_SELL_STOP
            )
        return _mt5.ORDER_TYPE_BUY

    def _build_mt5_request(
        self, request: OrderRequest, order_type: int, price: float, symbol_info: Any
    ) -> dict[str, Any]:
        return {
            "action": _mt5.TRADE_ACTION_DEAL,
            "symbol": request.symbol,
            "volume": request.volume,
            "type": order_type,
            "price": price,
            "sl": request.stop_loss or 0.0,
            "tp": request.take_profit or 0.0,
            "deviation": request.deviation,
            "magic": request.magic_number,
            "comment": request.comment or "AI Execution",
            "type_time": _mt5.ORDER_TIME_GTC,
            "type_filling": _mt5.ORDER_FILLING_IOC,
        }
