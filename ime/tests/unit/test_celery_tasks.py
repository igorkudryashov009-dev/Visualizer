"""
PROMPT-17: Unit-тесты Celery задач с @pytest.mark.celery.
Вызов задач напрямую (без брокера) с моками pipeline и БД.
"""
from __future__ import annotations

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

import pytest
from unittest.mock import patch, MagicMock

try:
    import celery  # noqa: F401
    HAS_CELERY = True
except ImportError:
    HAS_CELERY = False

pytestmark = [pytest.mark.celery, pytest.mark.unit]
celery_mark = pytest.mark.skipif(not HAS_CELERY, reason="celery not installed")


@pytest.fixture(autouse=True)
def mock_db_status():
    with patch("ime.apps.worker.tasks.db_status.update_track_status_sync") as m:
        yield m


@pytest.fixture
def generation_request_dict():
    return {"track_id": "test-track-celery-1", "genre_key": "rock_top10"}


@celery_mark
def test_generate_track_task_calls_update_status(mock_db_status, generation_request_dict):
    """generate_track_task обновляет статус в БД при старте и при завершении."""
    import asyncio
    from ime.apps.worker.tasks.generation_tasks import generate_track_task
    from ime.services.ace.schemas import GeneratedTrack, TrackStatus
    with patch("ime.apps.worker.tasks.generation_tasks._make_pipeline") as mock_make:
        async def fake_generate(request):
            return GeneratedTrack(track_id=request.track_id, status=TrackStatus.PUBLISHED, audio_uri="file:///out.wav")
        mock_pipeline = MagicMock()
        mock_pipeline.generate_track = fake_generate
        mock_make.return_value = mock_pipeline
        result = generate_track_task(generation_request_dict)
    assert result["track_id"] == "test-track-celery-1"
    assert result.get("status") == "PUBLISHED"
    assert mock_db_status.call_count >= 2


@celery_mark
def test_generate_track_task_on_failure_updates_failed_status(mock_db_status, generation_request_dict):
    """При исключении статус обновляется на FAILED (без retry — max_retries=0 в тесте)."""
    from ime.apps.worker.tasks.generation_tasks import generate_track_task
    with patch("ime.apps.worker.tasks.generation_tasks._make_pipeline") as mock_make:
        mock_make.side_effect = RuntimeError("pipeline error")
        with patch.object(generate_track_task, "max_retries", 0):
            result = generate_track_task(generation_request_dict)
    assert result["status"] == "FAILED"
    assert "pipeline error" in result.get("error_message", "")


@celery_mark
def test_collect_daily_rotation_data_returns_dict():
    """collect_daily_rotation_data возвращает словарь от RotationETLPipeline."""
    from ime.apps.worker.tasks.rotation_tasks import collect_daily_rotation_data
    result = collect_daily_rotation_data()
    assert isinstance(result, dict)
    assert "collected" in result or "updated" in result or "errors" in result


@celery_mark
def test_update_rotation_scores_returns_dict():
    """update_rotation_scores возвращает словарь с ключом updated."""
    from ime.apps.worker.tasks.rotation_tasks import update_rotation_scores
    result = update_rotation_scores()
    assert isinstance(result, dict)
    assert "updated" in result


@celery_mark
def test_update_track_rotation_snapshot_returns_dict():
    """update_track_rotation_snapshot возвращает словарь с track_id и saved."""
    from ime.apps.worker.tasks.rotation_tasks import update_track_rotation_snapshot
    result = update_track_rotation_snapshot("track-123")
    assert result["track_id"] == "track-123"
    assert "saved" in result


@celery_mark
def test_replenish_segment_pool_returns_group_id():
    """replenish_segment_pool возвращает genre, count и group_id."""
    from ime.apps.worker.tasks.pool_tasks import replenish_segment_pool
    with patch("ime.apps.worker.tasks.pool_tasks.group") as mock_group:
        mock_group.return_value.apply_async.return_value = MagicMock(id="group-uuid")
        result = replenish_segment_pool("rock", count=3)
    assert result["genre"] == "rock"
    assert result["count"] == 3
    assert result["group_id"] == "group-uuid"


@celery_mark
def test_auto_publish_track_returns_dict():
    """auto_publish_track возвращает словарь с track_id и published/reason (делегирует в services)."""
    from ime.apps.worker.tasks.distribution_tasks import auto_publish_track
    with patch("ime.apps.worker.tasks.db_status.get_sync_engine") as mock_engine:
        mock_engine.return_value = None
        result = auto_publish_track("track-xyz")
    assert result["track_id"] == "track-xyz"
    assert "published" in result
    assert result.get("reason") in ("no_db", "track_not_found") or "error" in result


@celery_mark
def test_check_pool_levels_returns_replenished_list():
    """check_pool_levels возвращает словарь с replenished."""
    from ime.apps.worker.tasks.beat_tasks import check_pool_levels
    result = check_pool_levels()
    assert "replenished" in result
    assert isinstance(result["replenished"], list)


@celery_mark
def test_cleanup_old_temp_files_returns_deleted_count():
    """cleanup_old_temp_files возвращает словарь с deleted."""
    from ime.apps.worker.tasks.beat_tasks import cleanup_old_temp_files
    result = cleanup_old_temp_files()
    assert "deleted" in result
    assert isinstance(result["deleted"], int)


def test_rotation_etl_pipeline_run_daily():
    """RotationETLPipeline.run_daily возвращает статистику."""
    from ime.apps.worker.rotation_etl import RotationETLPipeline
    pipeline = RotationETLPipeline()
    out = pipeline.run_daily()
    assert "collected" in out or "updated" in out or "errors" in out


def test_distro_uploader_upload_track():
    """DistroKidUploader.upload_track возвращает success и external_id."""
    from ime.apps.worker.distro_uploader import DistroKidUploader
    uploader = DistroKidUploader()
    out = uploader.upload_track("track-1")
    assert out["success"] is True
    assert "external_id" in out
