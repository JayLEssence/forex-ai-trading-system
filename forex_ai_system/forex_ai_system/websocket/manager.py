from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()


class WebSocketManager:
    def __init__(self):
        self.active_connections: dict[str, list[WebSocket]] = {}
        self.user_connections: dict[int, list[WebSocket]] = {}
        self._heartbeat_task: asyncio.Task | None = None

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        logger.info(f"WebSocket connected from {websocket.client}")

    def disconnect(self, websocket: WebSocket):
        for channel in list(self.active_connections.keys()):
            if websocket in self.active_connections[channel]:
                self.active_connections[channel].remove(websocket)
                if not self.active_connections[channel]:
                    del self.active_connections[channel]

        for user_id in list(self.user_connections.keys()):
            if websocket in self.user_connections[user_id]:
                self.user_connections[user_id].remove(websocket)
                if not self.user_connections[user_id]:
                    del self.user_connections[user_id]

    async def subscribe(self, websocket: WebSocket, channel: str):
        if channel not in self.active_connections:
            self.active_connections[channel] = []
        self.active_connections[channel].append(websocket)
        logger.debug(f"WebSocket subscribed to {channel}")

    async def unsubscribe(self, websocket: WebSocket, channel: str):
        if channel in self.active_connections:
            if websocket in self.active_connections[channel]:
                self.active_connections[channel].remove(websocket)

    async def broadcast(self, channel: str, message: dict[str, Any]):
        if channel not in self.active_connections:
            return

        message["timestamp"] = datetime.now(UTC).isoformat()
        disconnected = []

        for connection in self.active_connections[channel]:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.debug(f"Failed to send message to WebSocket: {e}")
                disconnected.append(connection)

        for conn in disconnected:
            self.disconnect(conn)

    async def broadcast_to_user(self, user_id: int, message: dict[str, Any]):
        if user_id not in self.user_connections:
            return

        disconnected = []
        for connection in self.user_connections[user_id]:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.debug(f"Failed to send message to user {user_id}: {e}")
                disconnected.append(connection)

        for conn in disconnected:
            self.disconnect(conn)

    async def broadcast_price(self, symbol: str, bid: float, ask: float):
        await self.broadcast("prices", {
            "type": "price",
            "symbol": symbol,
            "bid": bid,
            "ask": ask,
        })

    async def broadcast_signal(self, signal: dict[str, Any]):
        await self.broadcast("signals", {
            "type": "signal",
            "data": signal,
        })

    async def broadcast_alert(self, alert: dict[str, Any]):
        await self.broadcast("alerts", {
            "type": "alert",
            "data": alert,
        })

    async def broadcast_account_update(self, account: dict[str, Any]):
        await self.broadcast("account", {
            "type": "account_update",
            "data": account,
        })

    async def start_heartbeat(self):
        async def heartbeat():
            while True:
                await asyncio.sleep(settings.ws_heartbeat_interval)
                for channel in list(self.active_connections.keys()):
                    disconnected = []
                    for connection in self.active_connections[channel]:
                        try:
                            await connection.send_json({"type": "heartbeat"})
                        except Exception as e:
                            logger.debug(f"WebSocket heartbeat failed: {e}")
                            disconnected.append(connection)
                    for conn in disconnected:
                        self.disconnect(conn)

        self._heartbeat_task = asyncio.create_task(heartbeat())

    async def close_all(self):
        for channel in list(self.active_connections.keys()):
            for connection in self.active_connections[channel]:
                try:
                    await connection.close()
                except Exception as e:
                    logger.debug(f"Failed to close WebSocket connection: {e}")
        self.active_connections.clear()
        self.user_connections.clear()

        if self._heartbeat_task:
            self._heartbeat_task.cancel()

    @property
    def connection_count(self) -> int:
        unique = set()
        for conns in self.active_connections.values():
            unique.update(conns)
        return len(unique)

    @property
    def channels(self) -> list[str]:
        return list(self.active_connections.keys())
