"""
WebSocket event schemas and builders.
All messages follow the envelope:
  { "event": <EventType>, "data": <payload>, "ts": <unix_float> }
"""
from __future__ import annotations

import time
from enum import StrEnum
from typing import Any, Optional
from pydantic import BaseModel, Field


# ──────────────────────────────────────────
# Event type registry
# ──────────────────────────────────────────

class EventType(StrEnum):
    # System
    CONNECTED      = "connected"
    DISCONNECTED   = "disconnected"
    PING           = "ping"
    PONG           = "pong"
    ERROR          = "error"

    # Rooms
    JOIN_ROOM      = "join_room"
    LEAVE_ROOM     = "leave_room"
    ROOM_JOINED    = "room_joined"
    ROOM_LEFT      = "room_left"
    ROOM_USERS     = "room_users"

    # Messaging
    MESSAGE        = "message"
    DIRECT_MESSAGE = "direct_message"
    BROADCAST      = "broadcast"

    # Presence
    USER_JOINED    = "user_joined"
    USER_LEFT      = "user_left"
    PRESENCE_LIST  = "presence_list"

    # Typing
    TYPING_START   = "typing_start"
    TYPING_STOP    = "typing_stop"

    # Admin
    KICK           = "kick"
    BAN            = "ban"
    STATS          = "stats"


# ──────────────────────────────────────────
# Payload schemas
# ──────────────────────────────────────────

class SystemEvent(BaseModel):
    message: str
    connection_id: Optional[str] = None
    server_time: Optional[float] = None


class ErrorEvent(BaseModel):
    code: str
    message: str
    detail: Optional[str] = None


class MessageEvent(BaseModel):
    room: str
    content: str
    sender_id: str
    sender_name: str
    message_id: Optional[str] = None


class DirectMessageEvent(BaseModel):
    target_user_id: str
    content: str
    sender_id: str
    sender_name: str


class RoomEvent(BaseModel):
    room: str
    user_id: Optional[str] = None
    username: Optional[str] = None
    users: Optional[list[str]] = None


class PresenceEvent(BaseModel):
    user_id: str
    username: str
    connection_id: Optional[str] = None
    action: str  # "joined" | "left"


class TypingEvent(BaseModel):
    room: str
    user_id: str
    username: str


class StatsEvent(BaseModel):
    total_connections: int
    unique_users: int
    active_rooms: int
    rooms: dict[str, int] = Field(default_factory=dict)


# ──────────────────────────────────────────
# Inbound client message
# ──────────────────────────────────────────

class InboundMessage(BaseModel):
    event: EventType
    data: dict[str, Any] = Field(default_factory=dict)


# ──────────────────────────────────────────
# Envelope builder
# ──────────────────────────────────────────

def build_event(
    event: EventType,
    data: BaseModel | dict[str, Any],
    ts: Optional[float] = None,
) -> dict[str, Any]:
    """Build the standard envelope dict."""
    payload = data.model_dump() if isinstance(data, BaseModel) else data
    return {
        "event": str(event),
        "data": payload,
        "ts": ts or time.time(),
    }


# ──────────────────────────────────────────
# Router map  event → handler name
# ──────────────────────────────────────────

# Used by the dispatcher in routes.py
INBOUND_EVENTS: set[EventType] = {
    EventType.PONG,
    EventType.JOIN_ROOM,
    EventType.LEAVE_ROOM,
    EventType.MESSAGE,
    EventType.DIRECT_MESSAGE,
    EventType.TYPING_START,
    EventType.TYPING_STOP,
    EventType.STATS,
    EventType.ROOM_USERS,
}
