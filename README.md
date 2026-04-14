# Advanced WebSocket Service with Nginx Load Balancing

Production-grade real-time messaging platform built with **FastAPI**, **Nginx Load Balancer**, **Redis Pub/Sub**, and **async PostgreSQL**. Supports horizontal scaling across multiple instances with automatic load distribution.

---

## Architecture

```
app/
├── core/
│   ├── config.py          # Pydantic-settings with .env support
│   └── security.py        # JWT creation/validation, WS auth, RBAC helpers
│
├── ws/
│   ├── manager.py         # In-process connection registry + heartbeat + rate limiting
│   ├── events.py          # Typed event enums, Pydantic payloads, envelope builder
│   └── redis_pubsub.py    # Cross-process fan-out via Redis Pub/Sub + presence store
│
├── db/
│   ├── models.py          # SQLAlchemy async ORM (User, Room, Message, ConnectionLog)
│   └── session.py         # Async session factory + FastAPI dependency
│
├── api/
│   └── routes.py          # HTTP REST + /ws WebSocket endpoint + event dispatcher
│
└── main.py                # App factory, lifespan, CORS, middleware, uvicorn runner
```

---

## Key Features

| Feature | Implementation |
|---|---|
| JWT authentication | Query param `?token=` or `Sec-WebSocket-Protocol: token, <jwt>` |
| Per-user connection cap | Configurable `WS_MAX_CONNECTIONS_PER_USER` |
| Rate limiting | Sliding window (in-process + optional Redis global) |
| Horizontal scaling | Redis Pub/Sub channels: broadcast / per-user / per-room |
| Presence tracking | Redis hash per room with 24-hour TTL |
| Message persistence | Async background task writes to PostgreSQL |
| Audit trail | `ConnectionLog` table records every connect/disconnect |
| Heartbeat | Server-side ping loop prunes ghost connections |
| RBAC | `require_roles()` dependency for admin endpoints |

---

## WebSocket Message Protocol

Every message is a JSON envelope:
```json
{ "event": "<EventType>", "data": { ... }, "ts": 1712345678.9 }
```

### Client → Server events

| Event | Required data fields |
|---|---|
| `pong` | _(none)_ |
| `join_room` | `room` |
| `leave_room` | `room` |
| `room_users` | `room` |
| `message` | `room`, `content` |
| `direct_message` | `target_user_id`, `content` |
| `typing_start` | `room` |
| `typing_stop` | `room` |
| `stats` | _(admin only, none)_ |

### Server → Client events

`connected`, `ping`, `error`, `room_joined`, `room_left`, `presence_list`, `user_joined`, `user_left`, `message`, `direct_message`, `broadcast`, `stats`

---

## Getting Started

### 1. Prerequisites
- Python 3.12+
- PostgreSQL 15+
- Redis 7+

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure environment
```bash
cp .env.example .env
# Edit .env — at minimum set DATABASE_URL, REDIS_URL, SECRET_KEY
```

### 4. Run
```bash
python -m app.main
# or
uvicorn app.main:app --reload
```

### 5. API docs (DEBUG mode only)
```
http://localhost:8000/docs
```

---

## Example WebSocket session (JavaScript)

```js
const token = "<your_jwt>";
const ws = new WebSocket(`ws://localhost:8000/api/v1/ws?token=${token}`);

ws.onmessage = ({ data }) => console.log(JSON.parse(data));

// Join a room
ws.send(JSON.stringify({ event: "join_room", data: { room: "general" } }));

// Send a message
ws.send(JSON.stringify({
  event: "message",
  data: { room: "general", content: "Hello!" }
}));

// Reply to server pings
ws.onmessage = ({ data }) => {
  const msg = JSON.parse(data);
  if (msg.event === "ping") ws.send(JSON.stringify({ event: "pong", data: {} }));
};
```

---

## Scaling horizontally

Run multiple instances — each subscribes to the same Redis channels.  
Any `publish_*` call in `redis_pubsub.py` reaches all instances automatically.

```
Instance A ──┐
Instance B ──┤── Redis Pub/Sub ── fan-out to all instances
Instance C ──┘
```

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | _(required)_ | JWT signing key |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async PostgreSQL DSN |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL |
| `WS_HEARTBEAT_INTERVAL` | `30` | Seconds between pings |
| `WS_MAX_CONNECTIONS_PER_USER` | `5` | Max simultaneous connections per user |
| `WS_RATE_LIMIT_MESSAGES` | `100` | Max messages per rate window |
| `WS_RATE_LIMIT_WINDOW` | `60` | Rate limit window in seconds |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | JWT expiry |
| `LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |
