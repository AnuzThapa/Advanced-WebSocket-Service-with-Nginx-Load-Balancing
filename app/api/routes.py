"""
All HTTP and WebSocket routes.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    TokenData,
    TokenResponse,
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from app.db.models import ConnectionLog, Message, Room, RoomMember, User
from app.db.session import get_db
from app.ws.events import (
    EventType,
    InboundMessage,
    MessageEvent,
    PresenceEvent,
    RoomEvent,
    StatsEvent,
    TypingEvent,
    build_event,
)
from app.ws.manager import Connection, manager
from app.ws.redis_pubsub import redis_pubsub

logger = logging.getLogger(__name__)
router = APIRouter()


# ═══════════════════════════════════════════
# AUTH
# ═══════════════════════════════════════════

class RegisterRequest(BaseModel):
    username: str
    email: str
    password: str


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    exists = await db.execute(select(User).where(User.username == body.username))
    if exists.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Username already taken")

    user = User(
        username=body.username,
        email=body.email,
        hashed_password=hash_password(body.password),
        roles=["user"],
    )
    db.add(user)
    await db.flush()
    return {"id": user.id, "username": user.username}


@router.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.username == body.username))
    user: User | None = result.scalar_one_or_none()

    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if user.is_banned:
        raise HTTPException(status_code=403, detail="Account banned")

    token = create_access_token(
        {"sub": user.id, "username": user.username, "roles": user.roles}
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


# ═══════════════════════════════════════════
# ROOMS
# ═══════════════════════════════════════════

class CreateRoomRequest(BaseModel):
    name: str
    description: str = ""
    is_private: bool = False
    max_members: int = 100


@router.post("/rooms", status_code=201)
async def create_room(
    body: CreateRoomRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.execute(select(Room).where(Room.name == body.name))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Room name already taken")

    room = Room(
        name=body.name,
        description=body.description,
        is_private=body.is_private,
        owner_id=current_user.user_id,
        max_members=body.max_members,
    )
    db.add(room)
    await db.flush()
    return {"id": room.id, "name": room.name}


@router.get("/rooms")
async def list_rooms(
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(get_current_user),
):
    result = await db.execute(
        select(Room).where(Room.is_private == False).limit(50)  # noqa: E712
    )
    rooms = result.scalars().all()
    return [{"id": r.id, "name": r.name, "description": r.description} for r in rooms]


@router.get("/rooms/{room_name}/history")
async def room_history(
    room_name: str,
    limit: int = Query(50, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(get_current_user),
):
    room_result = await db.execute(select(Room).where(Room.name == room_name))
    room = room_result.scalar_one_or_none()
    if not room:
        raise HTTPException(404, "Room not found")

    msgs_result = await db.execute(
        select(Message)
        .where(Message.room_id == room.id, Message.is_deleted == False)  # noqa: E712
        .order_by(Message.created_at.desc())
        .limit(limit)
    )
    messages = msgs_result.scalars().all()
    return [m.to_dict() for m in reversed(messages)]


# ═══════════════════════════════════════════
# ADMIN
# ═══════════════════════════════════════════

@router.get("/admin/stats")
async def admin_stats(
    current_user: TokenData = Depends(require_roles("admin")),
):
    return manager.stats()


@router.post("/admin/broadcast")
async def admin_broadcast(
    payload: dict[str, Any],
    current_user: TokenData = Depends(require_roles("admin")),
):
    event = build_event(EventType.BROADCAST, payload)
    await redis_pubsub.publish_broadcast(event)
    return {"ok": True}


# ═══════════════════════════════════════════
# HEALTH
# ═══════════════════════════════════════════

@router.get("/health")
async def health():
    return {"status": "ok", "time": time.time(), "version": settings.APP_VERSION}


# ═══════════════════════════════════════════
# WEBSOCKET ENDPOINT
# ═══════════════════════════════════════════

@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    from app.core.security import authenticate_websocket  # local import avoids cycle

    # ── authenticate ───────────────────────
    try:
        token_data = await authenticate_websocket(websocket)
    except WebSocketDisconnect:
        return

    # ── connect ────────────────────────────
    try:
        conn: Connection = await manager.connect(websocket, token_data)
    except RuntimeError:
        return

    # ── log connection ─────────────────────
    asyncio.create_task(
        _log_connection(conn, "connect", websocket)
    )

    # ── broadcast presence ─────────────────
    presence_event = build_event(
        EventType.USER_JOINED,
        PresenceEvent(
            user_id=conn.user_id,
            username=conn.username,
            connection_id=conn.id,
            action="joined",
        ),
    )
    await redis_pubsub.publish_broadcast(presence_event)

    # ── main receive loop ──────────────────
    try:
        while True:
            try:
                raw = await websocket.receive_text()
            except WebSocketDisconnect:
                break

            conn.touch()

            # Rate limit check
            if not conn.check_rate_limit():
                await manager.send_error(conn.id, "RATE_LIMITED", "Slow down!")
                continue

            # Parse
            try:
                msg = InboundMessage.model_validate(json.loads(raw))
            except Exception:
                await manager.send_error(conn.id, "PARSE_ERROR", "Invalid message format")
                continue

            await _handle_event(conn, msg)

    finally:
        await manager.disconnect(conn.id)

        # Broadcast departure
        departure = build_event(
            EventType.USER_LEFT,
            PresenceEvent(
                user_id=conn.user_id,
                username=conn.username,
                connection_id=conn.id,
                action="left",
            ),
        )
        await redis_pubsub.publish_broadcast(departure)
        asyncio.create_task(_log_connection(conn, "disconnect", websocket))


# ──────────────────────────────────────────
# Event handler dispatcher
# ──────────────────────────────────────────

import asyncio  # noqa: E402  (after router definition to avoid issues)


async def _handle_event(conn: Connection, msg: InboundMessage) -> None:
    event = msg.event
    data = msg.data

    # ── PONG ──────────────────────────────
    if event == EventType.PONG:
        conn.touch()
        return

    # ── JOIN ROOM ─────────────────────────
    if event == EventType.JOIN_ROOM:
        room = data.get("room", "").strip()
        if not room:
            await manager.send_error(conn.id, "INVALID", "Room name required")
            return
        await manager.join_room(conn.id, room)
        await redis_pubsub.add_presence(room, conn.user_id, conn.username)

        # Ack to joiner
        await manager.send_to_connection(
            conn.id,
            build_event(EventType.ROOM_JOINED, RoomEvent(room=room)),
        )
        # Notify room
        await redis_pubsub.notify_room_message(
            room, conn.id, EventType.USER_JOINED,
            PresenceEvent(user_id=conn.user_id, username=conn.username, action="joined").model_dump(),
        )
        return

    # ── LEAVE ROOM ────────────────────────
    if event == EventType.LEAVE_ROOM:
        room = data.get("room", "").strip()
        if not room:
            return
        await manager.leave_room(conn.id, room)
        await redis_pubsub.remove_presence(room, conn.user_id)

        await manager.send_to_connection(
            conn.id,
            build_event(EventType.ROOM_LEFT, RoomEvent(room=room)),
        )
        await redis_pubsub.notify_room_message(
            room, conn.id, EventType.USER_LEFT,
            PresenceEvent(user_id=conn.user_id, username=conn.username, action="left").model_dump(),
        )
        return

    # ── ROOM USERS ────────────────────────
    if event == EventType.ROOM_USERS:
        room = data.get("room", "")
        presence = await redis_pubsub.get_presence(room)
        await manager.send_to_connection(
            conn.id,
            build_event(EventType.PRESENCE_LIST, {"room": room, "users": presence}),
        )
        return

    # ── MESSAGE ───────────────────────────
    if event == EventType.MESSAGE:
        room = data.get("room", "").strip()
        content = data.get("content", "").strip()
        if not room or not content:
            await manager.send_error(conn.id, "INVALID", "room and content required")
            return

        # Validate membership
        if room not in conn.rooms:
            await manager.send_error(conn.id, "NOT_IN_ROOM", f"Join '{room}' first")
            return

        msg_payload = MessageEvent(
            room=room,
            content=content[:settings.WS_MESSAGE_MAX_SIZE],
            sender_id=conn.user_id,
            sender_name=conn.username,
            message_id=str(uuid.uuid4()),
        )

        # Persist async
        asyncio.create_task(_persist_message(conn.user_id, room, content))

        # Deliver to all in room (including sender)
        event_data = build_event(EventType.MESSAGE, msg_payload)
        await redis_pubsub.publish_to_room(room, event_data)
        return

    # ── DIRECT MESSAGE ────────────────────
    if event == EventType.DIRECT_MESSAGE:
        target_user_id = data.get("target_user_id", "")
        content = data.get("content", "").strip()
        if not target_user_id or not content:
            await manager.send_error(conn.id, "INVALID", "target_user_id and content required")
            return

        dm_event = build_event(
            EventType.DIRECT_MESSAGE,
            {
                "sender_id": conn.user_id,
                "sender_name": conn.username,
                "content": content,
                "target_user_id": target_user_id,
            },
        )
        sent = await manager.send_to_user(target_user_id, dm_event)
        if not sent:
            await redis_pubsub.publish_to_user(target_user_id, dm_event)
        # Echo to sender
        await manager.send_to_connection(conn.id, dm_event)
        return

    # ── TYPING ────────────────────────────
    if event in (EventType.TYPING_START, EventType.TYPING_STOP):
        room = data.get("room", "")
        if room and room in conn.rooms:
            typing_event = build_event(
                event,
                TypingEvent(room=room, user_id=conn.user_id, username=conn.username),
            )
            await redis_pubsub.notify_room_message(room, conn.id, event, typing_event["data"])
        return

    # ── STATS (admin only) ────────────────
    if event == EventType.STATS:
        if "admin" not in conn.roles:
            await manager.send_error(conn.id, "FORBIDDEN", "Admins only")
            return
        stats = manager.stats()
        await manager.send_to_connection(
            conn.id,
            build_event(EventType.STATS, StatsEvent(**stats)),
        )
        return

    await manager.send_error(conn.id, "UNKNOWN_EVENT", f"Unknown event: {event}")


# ──────────────────────────────────────────
# Background helpers
# ──────────────────────────────────────────

async def _persist_message(user_id: str, room_name: str, content: str) -> None:
    from app.db.session import db_session

    try:
        async with db_session() as db:
            room_result = await db.execute(select(Room).where(Room.name == room_name))
            room = room_result.scalar_one_or_none()
            if room:
                db.add(Message(
                    room_id=room.id,
                    sender_id=user_id,
                    content=content,
                ))
    except Exception as exc:
        logger.error(f"Failed to persist message: {exc}")


async def _log_connection(conn: Connection, event: str, websocket: WebSocket) -> None:
    from app.db.session import db_session

    try:
        async with db_session() as db:
            db.add(ConnectionLog(
                user_id=conn.user_id,
                connection_id=conn.id,
                event=event,
                ip_address=websocket.client.host if websocket.client else None,
                user_agent=websocket.headers.get("user-agent"),
            ))
    except Exception as exc:
        logger.error(f"Failed to log connection event: {exc}")
