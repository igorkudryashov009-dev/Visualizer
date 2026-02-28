"""
PROMPT-16: Конфигурация API из переменных окружения (.env).
"""
from __future__ import annotations

import os
from typing import List


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip() or default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, str(default)))
    except ValueError:
        return default


def _env_bool(key: str, default: bool = False) -> bool:
    v = os.environ.get(key, "").strip().lower()
    return v in ("1", "true", "yes") if not default else v not in ("0", "false", "no")


class Settings:
    """Настройки приложения из env."""

    def __init__(self) -> None:
        self.app_name: str = _env("APP_NAME", "UAIP Visualizer API")
        self.debug: bool = _env_bool("DEBUG", False)
        self.cors_origins: str = _env("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
        self.gzip_min_size: int = _env_int("GZIP_MIN_SIZE", 1024)
        self.rate_limit_per_minute: int = _env_int("RATE_LIMIT_PER_MINUTE", 100)
        self.database_url: str = _env("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/visualizer")
        self.database_url_sync: str = _env("DATABASE_URL_SYNC", "postgresql://postgres:postgres@localhost:5432/visualizer")
        self.redis_url: str = _env("REDIS_URL", "redis://localhost:6379/0")
        self.kafka_bootstrap_servers: str = _env("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
        self.s3_endpoint: str = _env("S3_ENDPOINT", "")
        self.s3_bucket: str = _env("S3_BUCKET", "tracks")
        self.s3_region: str = _env("S3_REGION", "us-east-1")
        self.clap_model_path: str = _env("CLAP_MODEL_PATH", "")
        self.rotation_model_path: str = _env("ROTATION_MODEL_PATH", "")
        self.api_secret_key: str = _env("API_SECRET_KEY", "change-me-in-production")
        self.env: str = _env("ENV", "development").lower()

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def cors_origins_list(self) -> List[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]


def get_settings() -> Settings:
    return Settings()
