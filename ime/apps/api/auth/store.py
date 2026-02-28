"""
PROMPT-16: Хранилище API ключей — хеши bcrypt в PostgreSQL.
Схема: docs/security.md, таблица api_keys (key_prefix 12 символов, scopes для роли).
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

import structlog

logger = structlog.get_logger(__name__)

try:
    import bcrypt
    HAS_BCRYPT = True
except ImportError:
    HAS_BCRYPT = False
    bcrypt = None  # type: ignore


def hash_api_key(plain: str) -> str:
    """Хеширование ключа через bcrypt."""
    if not HAS_BCRYPT:
        raise RuntimeError("bcrypt is required for API key hashing. Install: pip install bcrypt")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain.encode("utf-8"), salt).decode("utf-8")


def verify_api_key(plain: str, hashed: str) -> bool:
    """Проверка ключа против хеша."""
    if not HAS_BCRYPT:
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def generate_api_key() -> str:
    """Генерация случайного ключа (32 байта, hex)."""
    return secrets.token_hex(32)


def _key_prefix(plain: str, length: int = 12) -> str:
    """Префикс ключа для поиска в БД (схема: VARCHAR(12))."""
    return plain[:length] if len(plain) >= length else plain


class APIKeyStore:
    """
    Хранилище API ключей в PostgreSQL.
    Таблица api_keys: id, name, key_prefix, key_hash, scopes (роль: read/write/admin), is_active, expires_at, created_at.
    """

    def __init__(self, db_pool: Any = None):
        self._db = db_pool

    async def get_by_key_hash_prefix(self, key_prefix: str) -> Optional[dict]:
        """Поиск по префиксу ключа (первые 12 символов)."""
        if self._db is None:
            return None
        try:
            row = await self._db.fetchrow(
                "SELECT id, name, key_prefix, key_hash, scopes, is_active, expires_at FROM api_keys WHERE key_prefix = $1",
                key_prefix[:12] if len(key_prefix) >= 12 else key_prefix,
            )
            return dict(row) if row else None
        except Exception as e:
            logger.warning("api_key_fetch_by_prefix_failed", error=str(e))
            return None

    async def get_by_plain_key(self, plain_key: str) -> Optional[dict]:
        """Найти ключ по plain key: поиск по key_prefix (12 символов), проверка bcrypt, is_active, expires_at."""
        if self._db is None:
            return None
        prefix = _key_prefix(plain_key)
        row = await self._db.fetchrow(
            "SELECT id, name, key_prefix, key_hash, scopes, is_active, expires_at FROM api_keys WHERE key_prefix = $1",
            prefix,
        )
        if not row:
            return None
        row = dict(row)
        if not verify_api_key(plain_key, row.get("key_hash", "")):
            return None
        if not row.get("is_active", True):
            return None
        expires_at = row.get("expires_at")
        if expires_at and expires_at < datetime.now(timezone.utc):
            return None
        try:
            await self._db.execute(
                "UPDATE api_keys SET last_used_at = $1 WHERE id = $2",
                datetime.now(timezone.utc),
                row["id"],
            )
        except Exception:
            pass
        return {
            "id": row["id"],
            "name": row.get("name", ""),
            "role": (row.get("scopes") or "").strip() or "read",
        }

    async def create(self, name: str, role: str) -> tuple[str, str]:
        """
        Создать новый API ключ. Возвращает (plain_key, key_id).
        Сохраняет key_hash и key_prefix в БД (схема api_keys).
        """
        plain = generate_api_key()
        key_hash = hash_api_key(plain)
        key_prefix = _key_prefix(plain)
        key_id = secrets.token_hex(8)
        expires_at = datetime.now(timezone.utc) + timedelta(days=365)
        created_at = datetime.now(timezone.utc)
        if self._db:
            try:
                await self._db.execute(
                    """
                    INSERT INTO api_keys (id, name, key_prefix, key_hash, scopes, is_active, expires_at, created_at)
                    VALUES ($1, $2, $3, $4, $5, true, $6, $7)
                    """,
                    key_id,
                    name,
                    key_prefix,
                    key_hash,
                    role.strip() or "read",
                    expires_at,
                    created_at,
                )
            except Exception as e:
                logger.warning("api_key_insert_failed", error=str(e))
        logger.info("api_key_created", key_id=key_id, name=name, role=role)
        return plain, key_id

    async def list_keys(self) -> list[dict]:
        """Список ключей (без key_hash). При отсутствии fetch() в обёртке возвращаем пустой список."""
        if self._db is None:
            return []
        try:
            if hasattr(self._db, "fetch"):
                rows = await self._db.fetch(
                    "SELECT id, name, key_prefix, scopes, is_active, created_at FROM api_keys ORDER BY created_at DESC"
                )
                return [dict(r) for r in rows] if rows else []
        except Exception as e:
            logger.warning("api_key_list_failed", error=str(e))
        return []
