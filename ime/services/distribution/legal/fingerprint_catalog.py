"""
PROMPT-29: AudioFingerprintCatalog — chromaprint fingerprint, регистрация и поиск схожих треков.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


def _get_engine():
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        return get_sync_engine()
    except Exception:
        return None


def _compute_fingerprint_chromaprint(audio_path: str) -> str | None:
    """Вычисляет chromaprint через pyacoustid (AcoustID) или fpcalc."""
    if not os.path.isfile(audio_path):
        return None
    try:
        import acoustid
        duration, fingerprint = acoustid.fingerprint_file(audio_path)
        return fingerprint or None
    except ImportError:
        pass
    try:
        import subprocess
        out = subprocess.run(
            ["fpcalc", "-raw", "-json", audio_path],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if out.returncode == 0 and out.stdout:
            import json
            data = json.loads(out.stdout.strip())
            return data.get("fingerprint")
    except Exception as e:
        logger.warning("fingerprint_fpcalc_failed", path=audio_path, error=str(e))
    return None


class AudioFingerprintCatalog:
    """
    Каталог аудио отпечатков: вычисление chromaprint, регистрация в PostgreSQL,
    поиск схожих треков по порогу similarity.
    """

    def __init__(self):
        self._engine = _get_engine()

    def compute_fingerprint(self, audio_path: str) -> str | None:
        """Вычисляет chromaprint fingerprint для файла. Требует pyacoustid или fpcalc."""
        return _compute_fingerprint_chromaprint(audio_path)

    def register_track(self, track_id: str, audio_path: str) -> bool:
        """
        Вычисляет fingerprint и сохраняет в PostgreSQL таблицу audio_fingerprints
        (track_id, fingerprint, computed_at).
        """
        fp = self.compute_fingerprint(audio_path)
        if not fp:
            logger.warning("register_track_no_fingerprint", track_id=track_id, path=audio_path)
            return False
        if not self._engine:
            logger.warning("register_track_no_db")
            return False
        try:
            from sqlalchemy import text
            with self._engine.begin() as conn:
                conn.execute(
                    text("""
                        INSERT INTO audio_fingerprints (track_id, fingerprint, computed_at)
                        VALUES (:track_id, :fingerprint, :computed_at)
                        ON CONFLICT (track_id) DO UPDATE SET
                            fingerprint = EXCLUDED.fingerprint,
                            computed_at = EXCLUDED.computed_at
                    """),
                    {"track_id": track_id, "fingerprint": fp, "computed_at": datetime.now(timezone.utc)},
                )
            logger.info("fingerprint_registered", track_id=track_id)
            return True
        except Exception as e:
            logger.warning("fingerprint_register_failed", track_id=track_id, error=str(e))
            return False

    def find_similar(self, audio_path: str, threshold: float = 0.15) -> list[dict[str, Any]]:
        """
        Вычисляет fingerprint нового файла и сравнивает со всеми в каталоге.
        Возвращает список схожих треков с полем similarity (0..1).
        """
        fp = self.compute_fingerprint(audio_path)
        if not fp or not self._engine:
            return []
        try:
            from sqlalchemy import text
            with self._engine.connect() as conn:
                rows = conn.execute(
                    text("SELECT track_id, fingerprint FROM audio_fingerprints"),
                ).fetchall()
        except Exception as e:
            logger.warning("find_similar_query_failed", error=str(e))
            return []

        results = []
        for row in rows or []:
            other_id, other_fp = row[0], row[1]
            if not other_fp:
                continue
            sim = _similarity(fp, other_fp)
            if sim >= (1.0 - threshold):
                results.append({"track_id": other_id, "similarity": round(sim, 4)})
        results.sort(key=lambda x: x["similarity"], reverse=True)
        return results


def _similarity(fp1: str, fp2: str) -> float:
    """
    Степень совпадения двух chromaprint (AcoustID).
    Chromaprint — строка base64-подобных символов; считаем долю совпадающих позиций
    или используем acoustid.compare (если доступен).
    """
    try:
        import acoustid
        return acoustid.compare(fp1, fp2)
    except (ImportError, AttributeError):
        pass
    if len(fp1) != len(fp2) or not fp1:
        return 0.0
    matches = sum(1 for a, b in zip(fp1, fp2) if a == b)
    return matches / len(fp1)
