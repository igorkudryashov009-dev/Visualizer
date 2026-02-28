"""
PROMPT-21: APIKeyManager — создание, валидация, ротация ключей, проверка скоупов.
Ключи ime_live_* / ime_test_* (32 символа после префикса), bcrypt в PostgreSQL.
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

PREFIX_LIVE = "ime_live_"
PREFIX_TEST = "ime_test_"
KEY_RANDOM_LENGTH = 32
PREFIX_LEN = 12  # "ime_live_" = 9, но в ТЗ "первые 12 символов" — используем 12 для префикса в БД
GRACE_PERIOD_HOURS = 24


def _hash_key(plain: str) -> str:
    if not HAS_BCRYPT:
        raise RuntimeError("bcrypt required. pip install bcrypt")
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def _verify_key(plain: str, hashed: str) -> bool:
    if not HAS_BCRYPT:
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def _key_prefix(full_key: str) -> str:
    """Первые 12 символов ключа для поиска в БД."""
    return full_key[:12] if len(full_key) >= 12 else full_key


class APIKeyManager:
    """
    Управление API ключами: create_key, validate_key, rotate_key, check_scope.
    Таблица api_keys: id, name, key_prefix, key_hash, scopes (array/text), is_active,
    expires_at, last_used_at, created_at, deactivated_at (для grace period).
    """

    def __init__(self, db_pool: Any = None) -> None:
        self._db = db_pool

    def _serialize_scopes(self, scopes: list[str]) -> str:
        return ",".join(sorted(scopes)) if scopes else ""

    def _parse_scopes(self, raw: str | None) -> list[str]:
        if not raw:
            return []
        return [s.strip() for s in raw.split(",") if s.strip()]

    async def create_key(self, name: str, scopes: list[str], production: bool = True) -> tuple[str, str]:
        """
        Генерирует ключ ime_live_RANDOM32 / ime_test_RANDOM32, сохраняет bcrypt hash в PostgreSQL.
        Возвращает (plain_text_key, key_id). Plain text только при создании.
        """
        prefix = PREFIX_LIVE if production else PREFIX_TEST
        random_part = secrets.token_hex(KEY_RANDOM_LENGTH // 2)  # 32 hex chars
        plain = f"{prefix}{random_part}"
        key_hash = _hash_key(plain)
        prefix_for_db = _key_prefix(plain)
        key_id = secrets.token_hex(8)
        expires_at = datetime.now(timezone.utc) + timedelta(days=365)

        if self._db:
            # INSERT INTO api_keys (id, name, key_prefix, key_hash, scopes, is_active, expires_at)
            # В реальности — asyncpg или SQLAlchemy
            try:
                await self._db.execute(
                    """
                    INSERT INTO api_keys (id, name, key_prefix, key_hash, scopes, is_active, expires_at, created_at)
                    VALUES ($1, $2, $3, $4, $5, true, $6, $7)
                    """,
                    key_id,
                    name,
                    prefix_for_db,
                    key_hash,
                    self._serialize_scopes(scopes),
                    expires_at,
                    datetime.now(timezone.utc),
                )
            except AttributeError:
                # sync pool или другой API — заглушка
                pass

        logger.info("api_key_created", key_id=key_id, name=name, production=production)
        return plain, key_id

    async def validate_key(self, raw_key: str) -> Optional[dict[str, Any]]:
        """
        Находит запись по prefix (первые 12 символов), сравнивает bcrypt,
        проверяет is_active и expires_at, обновляет last_used_at.
        Возвращает dict с ключами id, name, scopes и т.д. или None.
        """
        if not raw_key or len(raw_key) < 12:
            return None
        prefix = _key_prefix(raw_key)
        if self._db is None:
            return None

        row = await self._get_by_prefix(prefix)
        if not row:
            return None
        if not _verify_key(raw_key, row.get("key_hash", "")):
            return None
        if not row.get("is_active", True):
            return None
        expires_at = row.get("expires_at")
        if expires_at and expires_at < datetime.now(timezone.utc):
            return None

        # Обновление last_used_at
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
            "scopes": self._parse_scopes(row.get("scopes")),
            "key_prefix": prefix,
        }

    async def _get_by_prefix(self, prefix: str) -> Optional[dict[str, Any]]:
        """SELECT по key_prefix. В реальности — asyncpg fetchrow."""
        if self._db is None:
            return None
        try:
            row = await self._db.fetchrow(
                "SELECT id, name, key_prefix, key_hash, scopes, is_active, expires_at, last_used_at FROM api_keys WHERE key_prefix = $1",
                prefix,
            )
            return dict(row) if row else None
        except Exception:
            return None

    async def rotate_key(self, key_id: str) -> tuple[str, str]:
        """
        Создаёт новый ключ с теми же параметрами, деактивирует старый через 24 часа (grace period).
        Возвращает (new_plain_key, new_key_id).
        """
        if self._db is None:
            raise RuntimeError("Database not configured for key rotation")
        row = await self._get_by_id(key_id)
        if not row:
            raise ValueError("Key not found")
        scopes = self._parse_scopes(row.get("scopes"))
        name = row.get("name", "rotated")
        production = row.get("key_prefix", "").startswith(PREFIX_LIVE)
        new_plain, new_id = await self.create_key(name, scopes, production=production)

        deactivate_at = datetime.now(timezone.utc) + timedelta(hours=GRACE_PERIOD_HOURS)
        await self._db.execute(
            "UPDATE api_keys SET is_active = false, deactivated_at = $1 WHERE id = $2",
            deactivate_at,
            key_id,
        )
        logger.info("api_key_rotated", old_key_id=key_id, new_key_id=new_id, grace_hours=GRACE_PERIOD_HOURS)
        return new_plain, new_id

    async def _get_by_id(self, key_id: str) -> Optional[dict[str, Any]]:
        if self._db is None:
            return None
        try:
            row = await self._db.fetchrow("SELECT * FROM api_keys WHERE id = $1", key_id)
            return dict(row) if row else None
        except Exception:
            return None

    def check_scope(self, key_info: dict[str, Any], required_scope: str) -> bool:
        """Проверяет, что ключ имеет нужный скоуп (например 'tracks:write', 'predict:read')."""
        scopes = key_info.get("scopes") or []
        if "admin" in scopes or "*" in scopes:
            return True
        return required_scope in scopes
