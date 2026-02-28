"""
PROMPT-21: Middleware аудита — логирование POST/PUT/DELETE в таблицу audit_logs.
Поля: timestamp, api_key_id, method, path, status_code, ip_address, user_agent, request_body_hash (SHA256).
"""
from __future__ import annotations

import hashlib
from typing import Any, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

import structlog

logger = structlog.get_logger(__name__)


def _hash_body(body: bytes | None) -> str | None:
    """SHA256 от тела запроса (не сохраняем сам body)."""
    if not body:
        return None
    return hashlib.sha256(body).hexdigest()


async def _receive_cached(body: bytes):
    """Отдаёт body при первом вызове, затем пустой chunk."""
    yield {"type": "http.request", "body": body}
    while True:
        yield {"type": "http.request", "body": b""}


def _make_receive(body: bytes):
    sent: list[int] = []
    async def receive():
        if not sent:
            sent.append(1)
            return {"type": "http.request", "body": body}
        return {"type": "http.request", "body": b""}
    return receive


class AuditLogMiddleware(BaseHTTPMiddleware):
    """
    Логирует все POST, PUT, DELETE запросы в таблицу audit_logs (PostgreSQL):
    timestamp, api_key_id, method, path, status_code, ip_address, user_agent, request_body_hash.
    """

    def __init__(self, app: Any, db_pool: Any = None) -> None:
        super().__init__(app)
        self._db = db_pool

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.method not in ("POST", "PUT", "DELETE"):
            return await call_next(request)

        body_bytes: bytes = b""
        try:
            body_bytes = await request.body()
            request._receive = _make_receive(body_bytes)
        except Exception:
            pass

        response = await call_next(request)

        api_key_id = (request.headers.get("X-API-Key") or "")[:12] or None
        if hasattr(request.state, "api_key_id"):
            api_key_id = getattr(request.state, "api_key_id", api_key_id)

        ip = request.client.host if request.client else None
        user_agent = request.headers.get("user-agent") or ""
        body_hash = _hash_body(body_bytes) if body_bytes else None

        db = self._db or getattr(request.app.state, "db_pool", None)
        await self._write_audit(
            db=db,
            api_key_id=api_key_id,
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            ip_address=ip,
            user_agent=user_agent,
            request_body_hash=body_hash,
        )
        return response

    async def _write_audit(
        self,
        db: Any,
        api_key_id: str | None,
        method: str,
        path: str,
        status_code: int,
        ip_address: str | None,
        user_agent: str,
        request_body_hash: str | None,
    ) -> None:
        """Запись в таблицу audit_logs."""
        if db is None:
            logger.info(
                "audit_log",
                api_key_id=api_key_id,
                method=method,
                path=path,
                status_code=status_code,
                ip_address=ip_address,
                request_body_hash=request_body_hash,
            )
            return
        try:
            from datetime import datetime, timezone
            await db.execute(
                """
                INSERT INTO audit_logs (timestamp, api_key_id, method, path, status_code, ip_address, user_agent, request_body_hash)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                """,
                datetime.now(timezone.utc),
                api_key_id,
                method,
                path,
                status_code,
                ip_address or "",
                user_agent[:512],
                request_body_hash,
            )
        except Exception as e:
            logger.warning("audit_log_write_failed", error=str(e))
