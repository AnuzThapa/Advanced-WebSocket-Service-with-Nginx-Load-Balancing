from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import List


class Settings(BaseSettings):
    # Application
    APP_NAME: str = "Advanced WebSocket Service"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "development"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Security
    SECRET_KEY: str = "super-secret-key-change-in-production-min-32-chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    ALLOWED_ORIGINS: List[str] = [
        "http://localhost",
        "http://localhost:80",
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8000",
        "http://localhost:8001",
        "http://localhost:8002",
        "http://localhost:8003",
        "http://127.0.0.1",
        "http://127.0.0.1:80",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8000",
        "http://127.0.0.1:8001",
        "http://127.0.0.1:8002",
        "http://127.0.0.1:8003",
    ]

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:anuj345@localhost:5432/wsdb"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_CHANNEL_PREFIX: str = "ws:channel:"
    REDIS_USER_CHANNEL: str = "ws:user:"
    REDIS_BROADCAST_CHANNEL: str = "ws:broadcast"

    # WebSocket
    WS_HEARTBEAT_INTERVAL: int = 30       # seconds
    WS_MAX_CONNECTIONS_PER_USER: int = 5
    WS_MESSAGE_MAX_SIZE: int = 65536       # 64 KB
    WS_RATE_LIMIT_MESSAGES: int = 100      # messages per window
    WS_RATE_LIMIT_WINDOW: int = 60         # seconds

    # Logging
    LOG_LEVEL: str = "INFO"

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
