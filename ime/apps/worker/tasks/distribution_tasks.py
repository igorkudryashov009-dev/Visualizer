"""
PROMPT-17 / PROMPT-22: Celery задача auto_publish_track — делегирует в полную реализацию
ime.services.distribution.tasks.distribution_tasks.auto_publish_track (Playwright, ISRC, теги, Slack).
"""
from __future__ import annotations

from typing import Any

import structlog

from ime.apps.worker.celery_app import app

logger = structlog.get_logger(__name__)


@app.task(
    name="ime.apps.worker.tasks.distribution_tasks.auto_publish_track",
    queue="processing",
    soft_time_limit=300,
    time_limit=360,
)
def auto_publish_track(track_id: str) -> dict[str, Any]:
    """
    Делегирует в ime.services.distribution.tasks.distribution_tasks.auto_publish_track
    (DistroKid Playwright, ISRCManager, AudioMetadataTagger, Slack).
    """
    from ime.services.distribution.tasks.distribution_tasks import auto_publish_track as _auto_publish
    return _auto_publish(track_id)
