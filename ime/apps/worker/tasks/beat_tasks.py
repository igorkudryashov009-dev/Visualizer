"""
PROMPT-17: Периодические задачи Beat — check_pool_levels, cleanup_old_temp_files, check_model_retraining.
"""
from __future__ import annotations

import os
import time
import glob

import structlog

from ime.apps.worker.celery_app import app
from ime.apps.worker.tasks.pool_tasks import replenish_segment_pool

logger = structlog.get_logger(__name__)

LOW_POOL_THRESHOLD = 100
TEMP_FILE_MAX_AGE_SEC = 24 * 3600


@app.task(name="ime.apps.worker.tasks.beat_tasks.check_pool_levels", queue="analytics")
def check_pool_levels() -> dict:
    """Каждые 30 минут: проверка уровня пула по жанрам, при необходимости запуск replenish_segment_pool."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        engine = get_sync_engine()
        if engine is None:
            return {"replenished": []}
        replenished = []
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT genre_key, COUNT(*) AS cnt FROM tracks
                WHERE status = 'PUBLISHED' GROUP BY genre_key
            """)).fetchall()
        for row in rows or []:
            genre_key, cnt = row[0], row[1]
            if cnt < LOW_POOL_THRESHOLD:
                replenish_segment_pool.delay(genre_key, count=20)
                replenished.append(genre_key)
        if replenished:
            logger.info("check_pool_levels_replenished", genres=replenished)
        return {"replenished": replenished}
    except Exception as exc:
        logger.warning("check_pool_levels_failed", error=str(exc))
        return {"replenished": [], "error": str(exc)}


@app.task(name="ime.apps.worker.tasks.beat_tasks.cleanup_old_temp_files", queue="processing")
def cleanup_old_temp_files() -> dict:
    """Удаление старых временных файлов (cron 03:00 UTC)."""
    deleted = 0
    tmp_dirs = [
        os.environ.get("TMPDIR", ""),
        os.environ.get("TEMP", ""),
        "/tmp",
        os.path.expanduser("~/tmp"),
    ]
    now = time.time()
    for d in tmp_dirs:
        if not d or not os.path.isdir(d):
            continue
        for pattern in ["ace_*", "ime_*", "celery_*"]:
            for path in glob.glob(os.path.join(d, pattern)):
                try:
                    if os.path.isdir(path):
                        if now - os.path.getmtime(path) > TEMP_FILE_MAX_AGE_SEC:
                            import shutil
                            shutil.rmtree(path, ignore_errors=True)
                            deleted += 1
                    elif now - os.path.getmtime(path) > TEMP_FILE_MAX_AGE_SEC:
                        os.remove(path)
                        deleted += 1
                except Exception:
                    pass
    logger.info("cleanup_old_temp_files_done", deleted=deleted)
    return {"deleted": deleted}


@app.task(name="ime.apps.worker.tasks.beat_tasks.check_model_retraining", queue="analytics")
def check_model_retraining() -> dict:
    """Понедельник 04:00 UTC: проверка необходимости переобучения и запуск AutoRetrainer.retrain_if_needed()."""
    try:
        from ime.ml.training.auto_retrainer import AutoRetrainer
        result = AutoRetrainer().retrain_if_needed()
        logger.info("check_model_retraining_done", **result)
        return result
    except Exception as exc:
        logger.exception("check_model_retraining_failed", error=str(exc))
        return {"triggered": False, "error": str(exc)}
