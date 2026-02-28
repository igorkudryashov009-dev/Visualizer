"""
PROMPT-24: ContentCalendar — сохранение контент-плана в social_posts_scheduled.
Celery Beat каждые 15 мин публикует pending посты.
"""
from __future__ import annotations

from datetime import date, datetime, timezone, timedelta
from typing import Any

import structlog

from .content_generator import SocialContentGenerator
from .schemas import CampaignDayItem

logger = structlog.get_logger(__name__)


class ContentCalendar:
    """Сохраняет контент-план релиза в PostgreSQL (social_posts_scheduled)."""

    def __init__(self, db_engine: Any = None) -> None:
        self._engine = db_engine

    def _get_engine(self) -> Any:
        if self._engine:
            return self._engine
        try:
            from ime.apps.worker.tasks.db_status import get_sync_engine
            return get_sync_engine()
        except Exception:
            return None

    def schedule_release_campaign(self, track: dict[str, Any] | Any) -> list[dict[str, Any]]:
        """Генерирует кампанию, сохраняет посты в social_posts_scheduled с status=pending."""
        t = track if isinstance(track, dict) else (getattr(track, "model_dump", lambda: {})() or {})
        track_id = t.get("track_id") or t.get("id", "")
        release_date = t.get("release_date")
        if not release_date:
            release_date = date.today()
        if isinstance(release_date, str):
            release_date = date.fromisoformat(release_date)
        generator = SocialContentGenerator()
        items = generator.generate_campaign(track)
        engine = self._get_engine()
        if not engine:
            logger.warning("content_calendar_no_db")
            return []
        inserted = []
        from sqlalchemy import text
        for item in items:
            scheduled_at = datetime(release_date.year, release_date.month, release_date.day, 12, 0, 0, tzinfo=timezone.utc) + timedelta(days=item.day_offset)
            content_full = item.content + (" " + " ".join(item.hashtags) if item.hashtags else "")
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("""
                        INSERT INTO social_posts_scheduled (track_id, platform, scheduled_at, content, media_path, status, post_type, day_offset)
                        VALUES (:track_id, :platform, :scheduled_at, :content, :media_path, 'pending', :post_type, :day_offset)
                        """),
                        {
                            "track_id": track_id,
                            "platform": item.platform,
                            "scheduled_at": scheduled_at,
                            "content": content_full[:7000],
                            "media_path": item.media_path,
                            "post_type": item.post_type,
                            "day_offset": item.day_offset,
                        },
                    )
                inserted.append({"track_id": track_id, "platform": item.platform, "day_offset": item.day_offset})
            except Exception as e:
                logger.warning("schedule_post_insert_failed", track_id=track_id, platform=item.platform, error=str(e))
        logger.info("release_campaign_scheduled", track_id=track_id, count=len(inserted))
        return inserted
