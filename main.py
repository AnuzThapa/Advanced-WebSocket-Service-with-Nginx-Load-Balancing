"""
Application entry-point.
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.db.session import create_all_tables
from app.ws.manager import manager
from app.ws.redis_pubsub import redis_pubsub

# ──────────────────────────────────────────
# Logging
# ──────────────────────────────────────────
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse



logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger(__name__)



# ──────────────────────────────────────────
# Lifespan
# ──────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── startup ───────────────────────────
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION} [{settings.ENVIRONMENT}]")

    # Database
    await create_all_tables()

    # Redis
    await redis_pubsub.connect()
    await redis_pubsub.start_listener(manager)

    # WebSocket heartbeat
    heartbeat_task = asyncio.create_task(
        manager.heartbeat_loop(), name="ws-heartbeat"
    )

    logger.info("Startup complete — ready to accept connections")
    yield

    # ── shutdown ──────────────────────────
    logger.info("Shutting down…")
    heartbeat_task.cancel()
    await redis_pubsub.close()
    logger.info("Shutdown complete")


# ──────────────────────────────────────────
# App factory
# ──────────────────────────────────────────

def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        docs_url="/docs" if settings.DEBUG else None,
        redoc_url="/redoc" if settings.DEBUG else None,
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Request timing middleware ─────────
    @app.middleware("http")
    async def add_process_time(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        response.headers["X-Process-Time"] = f"{elapsed:.4f}"
        return response

    # ── Global exception handler ──────────
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.exception(f"Unhandled error on {request.url}: {exc}")
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    # ── Routes ────────────────────────────
    from app.api.routes import router
    app.include_router(router, prefix="/api/v1")

    # ── Health check endpoint ─────────────
    @app.get("/health")
    async def health_check():
        """Health check endpoint for load balancers and monitoring."""
        return {
            "status": "ok",
            "version": settings.APP_VERSION,
            "connections": manager.connections_count(),
        }

    return app


app = create_app()


# ──────────────────────────────────────────
# Dev runner
# ──────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level=settings.LOG_LEVEL.lower(),
        ws_ping_interval=settings.WS_HEARTBEAT_INTERVAL,
        ws_ping_timeout=settings.WS_HEARTBEAT_INTERVAL * 2,
    )
