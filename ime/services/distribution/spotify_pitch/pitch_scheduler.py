"""
PROMPT-23: PitchScheduler — оптимальное время подачи питча: ровно за 7 дней до release_date.
Celery Beat проверяет scheduled питчи каждый день в 10:00 UTC.
"""
from __future__ import annotations

from datetime import date, datetime, timezone, timedelta
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

EDITORIAL_DAYS_BEFORE_RELEASE = 7
TOO_LATE_DAYS = 7


class PitchScheduler:
    """
    Вычисляет submit_time для питча: питч должен быть подан ровно за 7 дней до release_date.
    Если > 7 дней — планируем задачу на release_date - 7 дней.
    Если = 7 дней — отправить немедленно.
    Если < 7 дней — warning "Too late for editorial pitch", без питча.
    """

    def __init__(self, days_before: int = EDITORIAL_DAYS_BEFORE_RELEASE) -> None:
        self._days_before = days_before

    def schedule_pitch(self, track: dict[str, Any] | Any) -> dict[str, Any]:
        """
        Возвращает { submit_now: bool, submit_at: datetime | None, too_late: bool, reason: str }.
        Если submit_now — вызвать submit сразу. Если submit_at — поставить в очередь на это время.
        """
        release_date = getattr(track, "release_date", None) or (track.get("release_date") if isinstance(track, dict) else None)
        if not release_date:
            return {"submit_now": False, "submit_at": None, "too_late": True, "reason": "no_release_date"}
        if isinstance(release_date, str):
            release_date = date.fromisoformat(release_date)
        today = date.today()
        delta = (release_date - today).days
        if delta > self._days_before:
            submit_date = release_date - timedelta(days=self._days_before)
            submit_at = datetime(submit_date.year, submit_date.month, submit_date.day, 10, 0, 0, tzinfo=timezone.utc)
            return {
                "submit_now": False,
                "submit_at": submit_at,
                "too_late": False,
                "reason": f"scheduled_{submit_at.isoformat()}",
            }
        if delta == self._days_before:
            return {"submit_now": True, "submit_at": None, "too_late": False, "reason": "submit_today"}
        logger.warning("spotify_pitch_too_late", release_date=release_date, days_left=delta, message="Too late for editorial pitch")
        return {"submit_now": False, "submit_at": None, "too_late": True, "reason": "too_late_for_editorial_pitch"}
