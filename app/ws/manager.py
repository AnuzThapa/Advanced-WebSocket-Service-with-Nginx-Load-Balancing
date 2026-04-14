"""
ConnectionManager — tracks live WebSocket connections in-process and
delegates cross-process fan-out to RedisPubSub.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict
from typing import Any, Optional
from uuid import uuid4

from fastapi import WebSocket

from app.core.config import settings
from app.core.security import TokenData
from app.ws.events import (
    EventType,
    build_event,
    SystemEvent,
    ErrorEvent,
)

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────
# Connection wrapper
# ──────────────────────────────────────────

class Connection:
    """Wraps a single WebSocket with metadata."""

    def __init__(self, websocket: WebSocket, token_data: TokenData):
        self.id: str = str(uuid4())
        self.websocket = websocket
        self.user_id = token_data.user_id
        self.username = token_data.username
        self.roles = token_data.roles
        self.connected_at = time.time()
        self.last_seen = time.time()
        self.rooms: set[str] = set()
        # Rate limiting state
        self._msg_count = 0
        self._window_start = time.time()

    def touch(self) -> None:
        self.last_seen = time.time()

    def check_rate_limit(self) -> bool:
        """Returns True if the message is allowed, False if rate-limited."""
        now = time.time()
        if now - self._window_start > settings.WS_RATE_LIMIT_WINDOW:
            self._msg_count = 0
            self._window_start = now
        self._msg_count += 1
        return self._msg_count <= settings.WS_RATE_LIMIT_MESSAGES

    async def send_json(self, data: dict[str, Any]) -> None:
        try:
            await self.websocket.send_text(json.dumps(data))
        except Exception as exc:
            logger.warning(f"Send failed for conn {self.id}: {exc}")
            raise

    def to_dict(self) -> dict[str, Any]:
        return {
            "connection_id": self.id,
            "user_id": self.user_id,
            "username": self.username,
            "connected_at": self.connected_at,
            "last_seen": self.last_seen,
            "rooms": list(self.rooms),
        }


# ──────────────────────────────────────────
# Manager
# ──────────────────────────────────────────

class ConnectionManager:
    """
    Manages all active WebSocket connections for this process.

    Layout:
      _connections : conn_id  → Connection
      _user_conns  : user_id  → set[conn_id]
      _rooms       : room_id  → set[conn_id]
    """

    def __init__(self) -> None:
        self._connections: dict[str, Connection] = {}
        self._user_conns: dict[str, set[str]] = defaultdict(set)
        self._rooms: dict[str, set[str]] = defaultdict(set)
        self._lock = asyncio.Lock()

    # ── lifecycle ──────────────────────────

    async def connect(self, websocket: WebSocket, token_data: TokenData) -> Connection:
        async with self._lock:
            user_conns = self._user_conns[token_data.user_id]
            if len(user_conns) >= settings.WS_MAX_CONNECTIONS_PER_USER:
                await websocket.close(
                    code=4029,
                    reason="Too many connections for this user",
                )
                raise RuntimeError("Connection limit exceeded")

        await websocket.accept()
        conn = Connection(websocket, token_data)

        async with self._lock:
            self._connections[conn.id] = conn
            self._user_conns[conn.user_id].add(conn.id)

        logger.info(f"[WS] Connected: {conn.username} ({conn.id})")

        # Notify client
        await conn.send_json(
            build_event(
                EventType.CONNECTED,
                SystemEvent(
                    message="Connected to WebSocket server",
                    connection_id=conn.id,
                    server_time=time.time(),
                ),
            )
        )
        return conn

    async def disconnect(self, conn_id: str) -> Optional[Connection]:
        async with self._lock:
            conn = self._connections.pop(conn_id, None)
            if conn is None:
                return None
            self._user_conns[conn.user_id].discard(conn_id)
            if not self._user_conns[conn.user_id]:
                del self._user_conns[conn.user_id]
            for room in list(conn.rooms):
                self._rooms[room].discard(conn_id)
                if not self._rooms[room]:
                    del self._rooms[room]

        logger.info(f"[WS] Disconnected: {conn.username} ({conn_id})")
        return conn

    # ── room management ────────────────────

    async def join_room(self, conn_id: str, room: str) -> None:
        async with self._lock:
            conn = self._connections.get(conn_id)
            if conn:
                conn.rooms.add(room)
                self._rooms[room].add(conn_id)
        logger.debug(f"[WS] {conn_id} joined room '{room}'")

    async def leave_room(self, conn_id: str, room: str) -> None:
        async with self._lock:
            conn = self._connections.get(conn_id)
            if conn:
                conn.rooms.discard(room)
                self._rooms[room].discard(conn_id)
                if not self._rooms[room]:
                    del self._rooms[room]
        logger.debug(f"[WS] {conn_id} left room '{room}'")

    # ── send helpers ───────────────────────

    async def send_to_connection(
        self, conn_id: str, data: dict[str, Any]
    ) -> bool:
        conn = self._connections.get(conn_id)
        if not conn:
            return False
        try:
            await conn.send_json(data)
            return True
        except Exception:
            await self.disconnect(conn_id)
            return False

    async def send_to_user(
        self, user_id: str, data: dict[str, Any]
    ) -> int:
        """Send to all connections belonging to a user. Returns number of sends."""
        conn_ids = list(self._user_conns.get(user_id, set()))
        tasks = [self.send_to_connection(cid, data) for cid in conn_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return sum(1 for r in results if r is True)

    async def broadcast_to_room(
        self,
        room: str,
        data: dict[str, Any],
        exclude_conn_id: Optional[str] = None,
    ) -> int:
        conn_ids = list(self._rooms.get(room, set()))
        if exclude_conn_id:
            conn_ids = [c for c in conn_ids if c != exclude_conn_id]
        tasks = [self.send_to_connection(cid, data) for cid in conn_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return sum(1 for r in results if r is True)

    async def broadcast_all(
        self,
        data: dict[str, Any],
        exclude_conn_id: Optional[str] = None,
    ) -> int:
        conn_ids = list(self._connections.keys())
        if exclude_conn_id:
            conn_ids = [c for c in conn_ids if c != exclude_conn_id]
        tasks = [self.send_to_connection(cid, data) for cid in conn_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return sum(1 for r in results if r is True)

    # ── heartbeat ─────────────────────────

    async def heartbeat_loop(self) -> None:
        """Periodic ping to all connections; prune stale ones."""
        while True:
            await asyncio.sleep(settings.WS_HEARTBEAT_INTERVAL)
            now = time.time()
            stale: list[str] = []
            async with self._lock:
                for conn_id, conn in list(self._connections.items()):
                    if now - conn.last_seen > settings.WS_HEARTBEAT_INTERVAL * 3:
                        stale.append(conn_id)

            for conn_id in stale:
                logger.warning(f"[WS] Pruning stale connection {conn_id}")
                await self.disconnect(conn_id)

            ping = build_event(EventType.PING, {"server_time": now})
            await self.broadcast_all(ping)

    # ── error helpers ──────────────────────

    async def send_error(
        self, conn_id: str, code: str, message: str
    ) -> None:
        await self.send_to_connection(
            conn_id,
            build_event(EventType.ERROR, ErrorEvent(code=code, message=message)),
        )

    # ── stats ─────────────────────────────

    def stats(self) -> dict[str, Any]:
        return {
            "total_connections": len(self._connections),
            "unique_users": len(self._user_conns),
            "active_rooms": len(self._rooms),
            "rooms": {r: len(c) for r, c in self._rooms.items()},
        }

    def get_connection(self, conn_id: str) -> Optional[Connection]:
        return self._connections.get(conn_id)


# Singleton
manager = ConnectionManager()
