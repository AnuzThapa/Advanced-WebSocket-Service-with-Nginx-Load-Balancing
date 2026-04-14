"""
Redis Pub/Sub bridge for horizontal scaling.

Architecture:
  - Each WS server instance subscribes to:
      • ws:broadcast          — global fan-out
      • ws:user:<user_id>     — per-user delivery
      • ws:channel:<room>     — per-room delivery
  - Any server (or background task) can publish to these channels and
    every instance will forward the message to its local connections.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Optional

import redis.asyncio as aioredis

from app.core.config import settings
from app.ws.events import build_event, EventType

logger = logging.getLogger(__name__)


class RedisPubSub:
    def __init__(self) -> None:
        self._redis: Optional[aioredis.Redis] = None
        self._pubsub: Optional[aioredis.client.PubSub] = None
        self._listener_task: Optional[asyncio.Task] = None
        # Injected by startup so we don't create a circular import
        self._manager = None

    # ── lifecycle ──────────────────────────

    async def connect(self) -> None:
        self._redis = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        await self._redis.ping()
        logger.info("[Redis] Connected")

    async def start_listener(self, manager) -> None:
        """Subscribe to all relevant channels and start the listener loop."""
        self._manager = manager
        self._pubsub = self._redis.pubsub()

        await self._pubsub.subscribe(
            settings.REDIS_BROADCAST_CHANNEL,
        )
        await self._pubsub.psubscribe(
            f"{settings.REDIS_CHANNEL_PREFIX}*",   # rooms
            f"{settings.REDIS_USER_CHANNEL}*",     # per-user
        )

        self._listener_task = asyncio.create_task(
            self._listen(), name="redis-pubsub-listener"
        )
        logger.info("[Redis] PubSub listener started")

    async def close(self) -> None:
        if self._listener_task:
            self._listener_task.cancel()
        if self._pubsub:
            await self._pubsub.unsubscribe()
            await self._pubsub.punsubscribe()
            await self._pubsub.close()
        if self._redis:
            await self._redis.aclose()
        logger.info("[Redis] Disconnected")

    # ── listener ──────────────────────────

    async def _listen(self) -> None:
        assert self._pubsub is not None
        try:
            async for raw in self._pubsub.listen():
                if raw["type"] not in ("message", "pmessage"):
                    continue
                channel: str = raw.get("channel") or raw.get("pattern", "")
                data_str: str = raw.get("data", "")
                await self._dispatch(channel, data_str)
        except asyncio.CancelledError:
            logger.info("[Redis] Listener cancelled")
        except Exception as exc:
            logger.exception(f"[Redis] Listener error: {exc}")

    async def _dispatch(self, channel: str, data_str: str) -> None:
        if not self._manager:
            return
        try:
            payload: dict[str, Any] = json.loads(data_str)
        except json.JSONDecodeError:
            logger.warning(f"[Redis] Bad JSON on channel {channel}")
            return

        # Global broadcast
        if channel == settings.REDIS_BROADCAST_CHANNEL:
            await self._manager.broadcast_all(payload)
            return

        # Per-user
        if channel.startswith(settings.REDIS_USER_CHANNEL):
            user_id = channel[len(settings.REDIS_USER_CHANNEL):]
            await self._manager.send_to_user(user_id, payload)
            return

        # Per-room
        if channel.startswith(settings.REDIS_CHANNEL_PREFIX):
            room = channel[len(settings.REDIS_CHANNEL_PREFIX):]
            exclude = payload.pop("__exclude_conn__", None)
            await self._manager.broadcast_to_room(room, payload, exclude_conn_id=exclude)
            return

        logger.debug(f"[Redis] Unhandled channel: {channel}")

    # ── publish helpers ────────────────────

    async def publish_broadcast(self, data: dict[str, Any]) -> None:
        await self._redis.publish(
            settings.REDIS_BROADCAST_CHANNEL,
            json.dumps(data),
        )

    async def publish_to_user(self, user_id: str, data: dict[str, Any]) -> None:
        channel = f"{settings.REDIS_USER_CHANNEL}{user_id}"
        await self._redis.publish(channel, json.dumps(data))

    async def publish_to_room(
        self,
        room: str,
        data: dict[str, Any],
        exclude_conn_id: Optional[str] = None,
    ) -> None:
        channel = f"{settings.REDIS_CHANNEL_PREFIX}{room}"
        payload = dict(data)
        if exclude_conn_id:
            payload["__exclude_conn__"] = exclude_conn_id
        await self._redis.publish(channel, json.dumps(payload))

    # ── presence helpers ───────────────────

    async def add_presence(self, room: str, user_id: str, username: str) -> None:
        key = f"presence:{room}"
        await self._redis.hset(key, user_id, username)
        await self._redis.expire(key, 86400)  # 24-hour TTL

    async def remove_presence(self, room: str, user_id: str) -> None:
        await self._redis.hdel(f"presence:{room}", user_id)

    async def get_presence(self, room: str) -> dict[str, str]:
        """Returns {user_id: username} for the room."""
        return await self._redis.hgetall(f"presence:{room}")

    # ── rate limiting (sliding window) ────

    async def check_global_rate_limit(
        self, key: str, limit: int, window: int
    ) -> bool:
        """
        Token-bucket style limiter backed by Redis.
        Returns True if request is allowed.
        """
        pipe = self._redis.pipeline(transaction=True)
        now = asyncio.get_event_loop().time()
        window_start = now - window
        full_key = f"rate:{key}"
        pipe.zremrangebyscore(full_key, 0, window_start)
        pipe.zadd(full_key, {str(now): now})
        pipe.zcard(full_key)
        pipe.expire(full_key, window)
        results = await pipe.execute()
        count = results[2]
        return count <= limit

    # ── pub/sub shortcut ──────────────────

    async def notify_room_message(
        self,
        room: str,
        sender_conn_id: str,
        event: EventType,
        data: dict[str, Any],
    ) -> None:
        """Publish a room event, excluding the sender."""
        payload = build_event(event, data)
        await self.publish_to_room(room, payload, exclude_conn_id=sender_conn_id)


# Singleton
redis_pubsub = RedisPubSub()
