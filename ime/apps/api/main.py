"""
PROMPT-16: Ядро приложения — create_app(), lifespan, роутинг, middleware.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .config import get_settings
from .db import AsyncPgPoolWrapper, HAS_ASYNCPG
from .dependencies import (
    set_db_pool,
    set_redis,
    set_kafka_producer,
    set_clap_model,
    set_rotation_model,
)
from .auth.store import APIKeyStore
from .auth.deps import set_api_key_store
from .auth.router import router as auth_router
from .middleware.request_id import RequestIDMiddleware
from .middleware.timing import TimingMiddleware
from .routers import health, tracks, analytics, webhooks, experiments
from .security import (
    get_limiter,
    set_limiter_instance,
    rate_limit_exceeded_handler,
    SecurityHeadersMiddleware,
    AuditLogMiddleware,
    InputValidatorMiddleware,
)

try:
    from slowapi.errors import RateLimitExceeded
except ImportError:
    RateLimitExceeded = None  # type: ignore

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: PostgreSQL, Redis, Kafka, ML. Shutdown: graceful close."""
    settings = get_settings()
    db_pool = None
    redis_client = None
    kafka_producer = None
    clap_model = None
    rotation_model = None

    # PostgreSQL (asyncpg pool для api_keys и audit_logs)
    db_pool = None
    if HAS_ASYNCPG:
        try:
            import asyncpg
            dsn = settings.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
            raw_pool = await asyncpg.create_pool(dsn, min_size=1, max_size=10, command_timeout=60)
            db_pool = AsyncPgPoolWrapper(raw_pool)
        except Exception as e:
            logger.warning("database_startup_skipped", error=str(e))
    else:
        logger.warning("database_startup_skipped", message="asyncpg not installed")

    # Redis
    try:
        import redis
        redis_client = redis.from_url(settings.redis_url)
        redis_client.ping()
    except Exception as e:
        logger.warning("redis_startup_skipped", error=str(e))
        redis_client = None

    # Kafka producer
    try:
        # from aiokafka import AIOKafkaProducer
        # kafka_producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_bootstrap_servers.split(","))
        # await kafka_producer.start()
        pass
    except Exception as e:
        logger.warning("kafka_startup_skipped", error=str(e))

    # ML models (CLAP, RotationPredictor)
    if settings.clap_model_path:
        try:
            # clap_model = load_clap(settings.clap_model_path)
            pass
        except Exception as e:
            logger.warning("clap_model_load_skipped", error=str(e))
    if settings.rotation_model_path:
        try:
            # rotation_model = load_rotation_predictor(settings.rotation_model_path)
            pass
        except Exception as e:
            logger.warning("rotation_model_load_skipped", error=str(e))

    set_db_pool(db_pool)
    set_redis(redis_client)
    set_kafka_producer(kafka_producer)
    set_clap_model(clap_model)
    set_rotation_model(rotation_model)
    set_api_key_store(APIKeyStore(db_pool))
    if hasattr(app, "state"):
        app.state.db_pool = db_pool

    logger.info("api_startup_complete")
    yield

    # Shutdown
    if db_pool is not None:
        try:
            await db_pool.close()
        except Exception as e:
            logger.warning("database_shutdown_error", error=str(e))
    if kafka_producer:
        try:
            await kafka_producer.stop()
        except Exception as e:
            logger.warning("kafka_shutdown_error", error=str(e))
    logger.info("api_shutdown_complete")


def create_app() -> FastAPI:
    """Factory-функция для инициализации FastAPI приложения."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        description="UAIP Visualizer API — ACE, DSP, ISE",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Middleware — порядок: последний добавленный выполняется первым (внешний слой).
    # RequestID -> Timing -> CORS -> GZip -> InputValidator -> AuditLog -> SecurityHeaders -> SlowAPI -> routes
    app.add_middleware(InputValidatorMiddleware)
    app.add_middleware(AuditLogMiddleware, db_pool=None)  # задаётся в lifespan через app.state.db_pool
    app.add_middleware(SecurityHeadersMiddleware)
    limiter = get_limiter()
    if limiter:
        app.state.limiter = limiter
        set_limiter_instance(limiter)
        try:
            from slowapi.middleware import SlowAPIMiddleware
            app.add_middleware(SlowAPIMiddleware)
        except ImportError:
            pass
        if RateLimitExceeded:
            app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    else:
        structlog.get_logger().info("slowapi_not_installed", message="Rate limit disabled")
    app.add_middleware(GZipMiddleware, minimum_size=settings.gzip_min_size)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(TimingMiddleware)
    app.add_middleware(RequestIDMiddleware)

    # Роутинг
    app.include_router(health.router)
    app.include_router(auth_router)
    app.include_router(tracks.router)
    app.include_router(analytics.router)
    app.include_router(webhooks.router)
    app.include_router(experiments.router)

    # IME и Stream (из существующих модулей)
    try:
        from ime.router import router as ime_router
        app.include_router(ime_router)
    except ImportError:
        try:
            from ...router import router as ime_router
            app.include_router(ime_router)
        except ImportError:
            pass
    try:
        from apps.ise.streaming.hls_server import router as stream_router
        app.include_router(stream_router)
    except ImportError:
        try:
            from ime.apps.ise.streaming.hls_server import router as stream_router
            app.include_router(stream_router)
        except ImportError:
            pass
    try:
        from apps.ise.streaming.websocket_events import router as ws_router
        app.include_router(ws_router)
    except ImportError:
        try:
            from ime.apps.ise.streaming.websocket_events import router as ws_router
            app.include_router(ws_router)
        except ImportError:
            pass

    return app


app = create_app()
