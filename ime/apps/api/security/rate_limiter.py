"""
PROMPT-21: Rate limiting через SlowAPI с Redis backend.
Лимиты по эндпоинтам: POST /tracks/generate 10/h, GET /tracks/* 200/h,
POST /predict/rotation 50/h, GET /stream/* без лимита.
Заголовки X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset.
429 с телом {error, retry_after, limit}.
"""
from __future__ import annotations

from typing import Callable

from starlette.requests import Request
from starlette.responses import JSONResponse

from ..config import get_settings

try:
    from slowapi import Limiter
    from slowapi.errors import RateLimitExceeded
    from slowapi.util import get_remote_address
    SLOWAPI_AVAILABLE = True
except ImportError:
    Limiter = None  # type: ignore
    RateLimitExceeded = None  # type: ignore
    get_remote_address = None  # type: ignore
    SLOWAPI_AVAILABLE = False


def _rate_limit_key(request: Request) -> str:
    """Ключ для лимита: по X-API-Key если есть, иначе по IP."""
    api_key = (request.headers.get("X-API-Key") or "").strip()
    if api_key:
        return f"apikey:{api_key}"
    addr = get_remote_address(request) if get_remote_address else "unknown"
    return f"ip:{addr}"


def get_limiter() -> Limiter | None:
    """Создаёт Limiter с Redis backend и key_func по API key."""
    if not SLOWAPI_AVAILABLE:
        return None
    settings = get_settings()
    return Limiter(
        key_func=_rate_limit_key,
        default_limits=[],  # лимиты только через декораторы на маршрутах
        storage_uri=settings.redis_url,
        headers_enabled=True,
    )


_limiter_instance: Limiter | None = None


def set_limiter_instance(limiter: Limiter | None) -> None:
    """Устанавливает глобальный экземпляр лимитера (вызывается из create_app)."""
    global _limiter_instance
    _limiter_instance = limiter


def get_limiter_instance() -> Limiter | None:
    """Возвращает экземпляр лимитера для декораторов в роутерах."""
    return _limiter_instance


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Обработчик 429: тело {error, retry_after, limit} и заголовок Retry-After."""
    if not exc:
        return JSONResponse(
            status_code=429,
            content={"error": "rate_limit_exceeded", "retry_after": 60, "limit": 0},
            headers={"Retry-After": "60"},
        )
    # exc.detail может содержать описание лимита; limit из контекста запроса
    limit_str = getattr(exc, "detail", "1/hour") or "1/hour"
    try:
        limit_num = int(limit_str.split("/")[0])
    except (ValueError, AttributeError):
        limit_num = 1
    retry_after = 3600 if "hour" in str(limit_str).lower() else 60
    return JSONResponse(
        status_code=429,
        content={
            "error": "rate_limit_exceeded",
            "retry_after": retry_after,
            "limit": limit_num,
        },
        headers={"Retry-After": str(retry_after)},
    )


# Константы лимитов для применения в роутерах
RATE_LIMIT_TRACKS_GENERATE = "10/hour"   # POST /tracks/generate
RATE_LIMIT_TRACKS_GET = "200/hour"       # GET /tracks/*
RATE_LIMIT_PREDICT_ROTATION = "50/hour"  # POST /predict/rotation
# GET /stream/* — без лимита (декоратор не навешиваем)
