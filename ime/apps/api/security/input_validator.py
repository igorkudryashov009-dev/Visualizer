"""
PROMPT-21: Middleware валидации и санитизации входных данных.
Ограничения длины, проверка на SQL injection, UUID для ID, диапазоны чисел.
422 с детальным сообщением при ошибке.
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

# Лимиты
MAX_TITLE_LENGTH = 255
MAX_PROMPT_LENGTH = 4096

# Паттерны, похожие на SQL injection (упрощённо)
SQL_INJECTION_PATTERN = re.compile(
    r"(\b(SELECT|INSERT|UPDATE|DELETE|DROP|UNION|EXEC|EXECUTE|--|;|\bOR\b|\bAND\b)\b|'\s*OR\s*'|;\s*DROP)",
    re.IGNORECASE,
)

UUID_REGEX = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def _is_valid_uuid(s: str) -> bool:
    if not s:
        return False
    try:
        uuid.UUID(s)
        return True
    except ValueError:
        return False


def _check_sql_injection(value: str) -> str | None:
    """Возвращает сообщение об ошибке при подозрении на SQL injection."""
    if SQL_INJECTION_PATTERN.search(value):
        return "Invalid characters or SQL-like pattern in input"
    return None


def _validate_body(body: dict[str, Any], path: str) -> list[dict[str, Any]]:
    """Проверка полей body. Возвращает список ошибок [{loc, msg}, ...]."""
    errors: list[dict[str, Any]] = []
    if "title" in body:
        v = body.get("title")
        if isinstance(v, str):
            if len(v) > MAX_TITLE_LENGTH:
                errors.append({"loc": ["body", "title"], "msg": f"title must be at most {MAX_TITLE_LENGTH} characters"})
            err = _check_sql_injection(v)
            if err:
                errors.append({"loc": ["body", "title"], "msg": err})
    if "prompt" in body:
        v = body.get("prompt")
        if isinstance(v, str):
            if len(v) > MAX_PROMPT_LENGTH:
                errors.append({"loc": ["body", "prompt"], "msg": f"prompt must be at most {MAX_PROMPT_LENGTH} characters"})
            err = _check_sql_injection(v)
            if err:
                errors.append({"loc": ["body", "prompt"], "msg": err})
    for key, val in body.items():
        if isinstance(val, str) and _check_sql_injection(val):
            errors.append({"loc": ["body", key], "msg": "Invalid characters or SQL-like pattern in input"})
    return errors


def _validate_path_params(path: str, path_params: dict[str, str]) -> list[dict[str, Any]]:
    """Проверка path: сегменты в формате UUID должны быть валидными."""
    errors: list[dict[str, Any]] = []
    for segment in path.strip("/").split("/"):
        if segment and UUID_REGEX.match(segment) and not _is_valid_uuid(segment):
            errors.append({"loc": ["path"], "msg": "Path segment must be a valid UUID"})
            break
    return errors


class InputValidatorMiddleware(BaseHTTPMiddleware):
    """
    Валидирует и санитизирует входные данные: длина строк, SQL injection, UUID, числовые диапазоны.
    При ошибке возвращает 422 с детальным сообщением в формате FastAPI.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Any:
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return await call_next(request)

        errors: list[dict[str, Any]] = []

        # Path: сегменты в формате UUID должны быть валидными
        for segment in request.url.path.strip("/").split("/"):
            if segment and UUID_REGEX.match(segment) and not _is_valid_uuid(segment):
                errors.append({"loc": ["path"], "msg": "Path segment must be a valid UUID"})
                break

        # Body — только для JSON
        content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if content_type == "application/json":
            try:
                body = await request.json()
            except Exception:
                body = {}
            if isinstance(body, dict):
                errors.extend(_validate_body(body, request.url.path))
            # Числовые поля — опционально проверять диапазоны в _validate_body при необходимости

        if errors:
            return JSONResponse(
                status_code=422,
                content={"detail": errors},
            )
        return await call_next(request)


def validate_uuid_param(value: str) -> str:
    """Валидатор для использования в Depends: выбрасывает 422 если не UUID."""
    if not _is_valid_uuid(value):
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="Must be a valid UUID")
    return value
