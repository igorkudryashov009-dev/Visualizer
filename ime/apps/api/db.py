"""
PROMPT-21: Обёртка asyncpg Pool для единого API execute/fetchrow.
Используется APIKeyStore, APIKeyManager и AuditLogMiddleware.
"""
from __future__ import annotations

from typing import Any, Optional

try:
    import asyncpg
    HAS_ASYNCPG = True
except ImportError:
    HAS_ASYNCPG = False
    asyncpg = None  # type: ignore


class AsyncPgPoolWrapper:
    """
    Предоставляет async execute(query, *args) и fetchrow(query, *args)
    поверх asyncpg.Pool (acquire → run → release).
    """

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def execute(self, query: str, *args: Any) -> str:
        """Выполнить запрос без возврата строк (INSERT, UPDATE)."""
        if self._pool is None:
            return "OK"
        async with self._pool.acquire() as conn:
            return await conn.execute(query, *args)

    async def fetchrow(self, query: str, *args: Any) -> Optional[Any]:
        """Выполнить запрос и вернуть одну строку (Record/dict) или None."""
        if self._pool is None:
            return None
        async with self._pool.acquire() as conn:
            return await conn.fetchrow(query, *args)

    async def fetch(self, query: str, *args: Any) -> list:
        """Выполнить запрос и вернуть список строк."""
        if self._pool is None:
            return []
        async with self._pool.acquire() as conn:
            return await conn.fetch(query, *args)

    async def close(self) -> None:
        """Закрыть пул."""
        if self._pool is not None and hasattr(self._pool, "close"):
            await self._pool.close()
