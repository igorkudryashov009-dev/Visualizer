"""
PROMPT-17: Celery application — Redis broker/backend, очереди generation/processing/analytics.
Concurrency, time limits, JSON serializer, result TTL 24h, worker_hijack_root_logger=False.
"""
from __future__ import annotations

import os

from celery import Celery

BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")

# Soft / hard time limits (сек). Hard = soft * 1.2
SOFT_GENERATION = 900
SOFT_PROCESSING = 300
SOFT_ANALYTICS = 60

app = Celery(
    "ime_worker",
    broker=BROKER_URL,
    backend=RESULT_BACKEND,
    include=[
        "ime.apps.worker.tasks.generation_tasks",
        "ime.apps.worker.tasks.rotation_tasks",
        "ime.apps.worker.tasks.pool_tasks",
        "ime.apps.worker.tasks.distribution_tasks",
        "ime.services.distribution.tasks.distribution_tasks",
        "ime.apps.worker.tasks.beat_tasks",
        "ime.apps.worker.tasks.email_tasks",
    ],
)

app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=24 * 3600,  # 24 часа TTL
    worker_hijack_root_logger=False,
    worker_send_task_events=True,
    task_send_sent_event=True,
    task_default_queue="processing",
    task_queues={
        "generation": {"exchange": "generation", "routing_key": "generation"},
        "processing": {"exchange": "processing", "routing_key": "processing"},
        "analytics": {"exchange": "analytics", "routing_key": "analytics"},
        "notifications": {"exchange": "notifications", "routing_key": "notifications"},
    },
    task_routes={
        "ime.apps.worker.tasks.generation_tasks.generate_track_task": {"queue": "generation"},
        "ime.apps.worker.tasks.rotation_tasks.*": {"queue": "analytics"},
        "ime.apps.worker.tasks.pool_tasks.*": {"queue": "analytics"},
        "ime.apps.worker.tasks.distribution_tasks.*": {"queue": "processing"},
        "ime.services.distribution.tasks.distribution_tasks.*": {"queue": "processing"},
        "ime.services.distribution.tasks.distribution_tasks.collect_social_analytics": {"queue": "analytics"},
        "ime.apps.worker.tasks.email_tasks.*": {"queue": "notifications"},
    },
    task_soft_time_limit=SOFT_PROCESSING,
    task_time_limit=int(SOFT_PROCESSING * 1.2),
    task_annotations={
        "ime.apps.worker.tasks.generation_tasks.generate_track_task": {
            "soft_time_limit": SOFT_GENERATION,
            "time_limit": int(SOFT_GENERATION * 1.2),
        },
        "ime.apps.worker.tasks.rotation_tasks.collect_daily_rotation_data": {
            "soft_time_limit": SOFT_ANALYTICS,
            "time_limit": int(SOFT_ANALYTICS * 1.2),
        },
        "ime.apps.worker.tasks.rotation_tasks.update_rotation_scores": {
            "soft_time_limit": SOFT_ANALYTICS,
            "time_limit": int(SOFT_ANALYTICS * 1.2),
        },
        "ime.apps.worker.tasks.rotation_tasks.update_track_rotation_snapshot": {
            "soft_time_limit": SOFT_ANALYTICS,
            "time_limit": int(SOFT_ANALYTICS * 1.2),
        },
        "ime.apps.worker.tasks.pool_tasks.replenish_segment_pool": {
            "soft_time_limit": SOFT_ANALYTICS,
            "time_limit": int(SOFT_ANALYTICS * 1.2),
        },
        "ime.apps.worker.tasks.beat_tasks.check_model_retraining": {
            "soft_time_limit": 3600,
            "time_limit": 4320,
        },
        "ime.apps.worker.tasks.distribution_tasks.auto_publish_track": {
            "soft_time_limit": SOFT_PROCESSING,
            "time_limit": int(SOFT_PROCESSING * 1.2),
        },
        "ime.services.distribution.tasks.distribution_tasks.auto_publish_track": {
            "soft_time_limit": SOFT_PROCESSING,
            "time_limit": int(SOFT_PROCESSING * 1.2),
        },
        "ime.services.distribution.tasks.distribution_tasks.submit_spotify_pitch": {
            "soft_time_limit": 120,
            "time_limit": 150,
        },
        "ime.services.distribution.tasks.distribution_tasks.run_daily_spotify_pitch_due": {
            "soft_time_limit": 300,
            "time_limit": 360,
        },
        "ime.services.distribution.tasks.distribution_tasks.check_spotify_pitch_results": {
            "soft_time_limit": 600,
            "time_limit": 720,
        },
        "ime.services.distribution.tasks.distribution_tasks.publish_scheduled_social_posts": {
            "soft_time_limit": 300,
            "time_limit": 360,
        },
        "ime.services.distribution.tasks.distribution_tasks.collect_social_analytics": {
            "soft_time_limit": 600,
            "time_limit": 720,
        },
    },
)
from ime.apps.worker.beat.schedule import beat_schedule
app.conf.beat_schedule = beat_schedule

# Concurrency задаётся при запуске воркеров:
# celery -A ime.apps.worker.celery_app worker -Q generation -c 2
# celery -A ime.apps.worker.celery_app worker -Q processing -c 8
# celery -A ime.apps.worker.celery_app worker -Q analytics -c 4
