"""
PROMPT-17: Celery Beat расписание — cron и interval для периодических задач.
"""
from __future__ import annotations

from celery.schedules import crontab

# Импорт имён задач (строки) для расписания
COLLECT_DAILY_ROTATION = "ime.apps.worker.tasks.rotation_tasks.collect_daily_rotation_data"
UPDATE_ROTATION_SCORES = "ime.apps.worker.tasks.rotation_tasks.update_rotation_scores"
CHECK_POOL_LEVELS = "ime.apps.worker.tasks.beat_tasks.check_pool_levels"
CLEANUP_OLD_TEMP_FILES = "ime.apps.worker.tasks.beat_tasks.cleanup_old_temp_files"
CHECK_MODEL_RETRAINING = "ime.apps.worker.tasks.beat_tasks.check_model_retraining"
RUN_DAILY_SPOTIFY_PITCH_DUE = "ime.services.distribution.tasks.distribution_tasks.run_daily_spotify_pitch_due"
CHECK_SPOTIFY_PITCH_RESULTS = "ime.services.distribution.tasks.distribution_tasks.check_spotify_pitch_results"
PUBLISH_SCHEDULED_SOCIAL_POSTS = "ime.services.distribution.tasks.distribution_tasks.publish_scheduled_social_posts"
COLLECT_SOCIAL_ANALYTICS = "ime.services.distribution.tasks.distribution_tasks.collect_social_analytics"

beat_schedule = {
    "collect_daily_rotation": {
        "task": COLLECT_DAILY_ROTATION,
        "schedule": crontab(hour=2, minute=0),  # 02:00 UTC ежедневно
        "options": {"queue": "analytics"},
    },
    "update_rotation_scores": {
        "task": UPDATE_ROTATION_SCORES,
        "schedule": 6 * 3600.0,  # каждые 6 часов (в секундах)
        "options": {"queue": "analytics"},
    },
    "check_pool_levels": {
        "task": CHECK_POOL_LEVELS,
        "schedule": 30 * 60.0,  # каждые 30 минут
        "options": {"queue": "analytics"},
    },
    "cleanup_old_temp_files": {
        "task": CLEANUP_OLD_TEMP_FILES,
        "schedule": crontab(hour=3, minute=0),  # 03:00 UTC ежедневно
        "options": {"queue": "processing"},
    },
    "check_model_retraining": {
        "task": CHECK_MODEL_RETRAINING,
        "schedule": crontab(hour=4, minute=0, day_of_week=1),  # понедельник 04:00 UTC
        "options": {"queue": "analytics"},
    },
    "run_daily_spotify_pitch_due": {
        "task": RUN_DAILY_SPOTIFY_PITCH_DUE,
        "schedule": crontab(hour=10, minute=0),  # 10:00 UTC ежедневно
        "options": {"queue": "processing"},
    },
    "check_spotify_pitch_results": {
        "task": CHECK_SPOTIFY_PITCH_RESULTS,
        "schedule": crontab(hour=11, minute=0, day_of_week=1),  # понедельник 11:00 UTC еженедельно
        "options": {"queue": "analytics"},
    },
    "publish_scheduled_social_posts": {
        "task": PUBLISH_SCHEDULED_SOCIAL_POSTS,
        "schedule": 15 * 60.0,  # каждые 15 минут
        "options": {"queue": "processing"},
    },
    "collect_social_analytics": {
        "task": COLLECT_SOCIAL_ANALYTICS,
        "schedule": crontab(hour=6, minute=0),  # 06:00 UTC ежедневно
        "options": {"queue": "analytics"},
    },
}
