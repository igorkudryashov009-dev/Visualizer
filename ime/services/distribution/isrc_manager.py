"""
PROMPT-22: ISRCManager — генерация ISRC в формате {country}{registrant}{year}{designation}.
Пример: USIME26XXXXX. Счётчик в PostgreSQL, атомарный issue_isrc(track_id).

Таблица: CREATE TABLE isrc_counter (id TEXT PRIMARY KEY DEFAULT 'default',
         next_designation BIGINT NOT NULL DEFAULT 1, updated_at TIMESTAMPTZ DEFAULT NOW());
"""
from __future__ import annotations

import os
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

COUNTRY_CODE = "US"
REGISTRANT_CODE = "IME"
# Год в 2 цифрах для designation (год выдачи кода)
ISRC_YEAR_DIGITS = 2


class ISRCManager:
    """
    Генерирует ISRC: {country_code}{registrant_code}{year}{designation_5digits}.
    Например USIME26XXXXX. Хранит счётчик следующего designation в PostgreSQL.
    """

    def __init__(self, db_pool: Any = None) -> None:
        self._db = db_pool or self._get_sync_engine()

    def _get_sync_engine(self) -> Any:
        try:
            from ime.apps.worker.tasks.db_status import get_sync_engine
            return get_sync_engine()
        except Exception:
            return None

    def issue_isrc(self, track_id: str) -> str | None:
        """
        Атомарно инкрементирует счётчик в БД и возвращает следующий ISRC.
        Формат: USIME + 2 цифры года + 5 цифр designation (zero-padded).
        """
        engine = self._db
        if engine is None:
            return self._fallback_isrc(track_id)
        try:
            from sqlalchemy import text
            from datetime import datetime
            year_suffix = datetime.utcnow().strftime("%y")
            with engine.begin() as conn:
                row = conn.execute(
                    text("""
                    INSERT INTO isrc_counter (id, next_designation, updated_at)
                    VALUES ('default', 1, NOW())
                    ON CONFLICT (id) DO UPDATE SET
                        next_designation = isrc_counter.next_designation + 1,
                        updated_at = NOW()
                    RETURNING next_designation
                    """)
                ).fetchone()
                if not row:
                    conn.execute(
                        text("INSERT INTO isrc_counter (id, next_designation, updated_at) VALUES ('default', 1, NOW())")
                    )
                    designation = 1
                else:
                    designation = row[0]
            designation_str = str(designation).zfill(5)
            isrc = f"{COUNTRY_CODE}{REGISTRANT_CODE}{year_suffix}{designation_str}"
            self._store_track_isrc(track_id, isrc)
            return isrc
        except Exception as e:
            logger.warning("isrc_issue_failed", track_id=track_id, error=str(e))
            return self._fallback_isrc(track_id)

    def _store_track_isrc(self, track_id: str, isrc: str) -> None:
        """Опционально сохранить привязку track_id -> isrc в БД."""
        engine = self._db
        if engine is None:
            return
        try:
            from sqlalchemy import text
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE tracks SET isrc = :isrc, updated_at = NOW() WHERE id = :id"),
                    {"isrc": isrc, "id": track_id},
                )
        except Exception:
            pass

    def _fallback_isrc(self, track_id: str) -> str:
        """Локальный fallback без БД: хеш от track_id в 5 цифр."""
        h = abs(hash(track_id)) % 100000
        from datetime import datetime
        year_suffix = datetime.utcnow().strftime("%y")
        return f"{COUNTRY_CODE}{REGISTRANT_CODE}{year_suffix}{str(h).zfill(5)}"
