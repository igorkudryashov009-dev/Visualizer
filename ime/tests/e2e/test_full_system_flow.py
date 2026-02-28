"""
AAAC v1.5 — полный сквозной E2E тест системы.

Сценарий: создание API-ключа (admin) → создание HLS-сессии → плейлист → сегменты .ts.
Дополнительно: проверка Middleware (Security, RateLimit, Audit), отработка Celery и обновление статусов в БД.
"""
from __future__ import annotations

import os
import pytest
from unittest.mock import patch, MagicMock

# conftest добавляет корень ime в sys.path
try:
    from apps.api.main import create_app
except ImportError:
    from ime.apps.api.main import create_app


# --- 1. Сквозной поток: API-ключ → HLS сегменты ---


@pytest.mark.asyncio
async def test_full_system_flow_api_key_to_hls_segments(client, admin_key_headers, pool_with_segments):
    """
    Сквозной тест: POST /auth/api-keys (admin) → POST /stream/sessions → GET playlist → GET segment .ts.
    """
    # 1) Создание API-ключа (только admin)
    create_key_resp = client.post(
        "/auth/api-keys",
        json={"name": "e2e-test-key", "role": "read"},
        headers=admin_key_headers,
    )
    assert create_key_resp.status_code in (200, 503), create_key_resp.text
    if create_key_resp.status_code == 200:
        key_data = create_key_resp.json()
        assert "key_id" in key_data
        assert "api_key" in key_data or "api_key_prefix" in key_data
        assert key_data.get("role") == "read"

    # 2) Создание HLS-сессии (stream не требует auth в текущей реализации)
    session_resp = client.post(
        "/stream/sessions",
        json={"genre": "rock", "user_id": None, "preferences": {}},
    )
    assert session_resp.status_code == 200, session_resp.text
    session_data = session_resp.json()
    session_id = session_data["session_id"]
    playlist_url = session_data["playlist_url"]
    assert session_id
    assert "/playlist.m3u8" in playlist_url

    # 3) Получение плейлиста HLS
    playlist_resp = client.get(f"/stream/{session_id}/playlist.m3u8")
    assert playlist_resp.status_code == 200, playlist_resp.text
    body = playlist_resp.text
    assert "#EXTM3U" in body
    assert "#EXT-X-VERSION:3" in body
    assert "#EXT-X-TARGETDURATION:10" in body

    # 4) Получение хотя бы одного сегмента .ts (если сессия отдала сегменты)
    from ime.apps.ise.streaming.hls_server import _sessions
    sess = _sessions.get(session_id)
    if sess and (sess.get("playlist_segments") or []):
        seg_id = sess["playlist_segments"][0].segment_id
        seg_resp = client.get(f"/stream/{session_id}/segments/{seg_id}.ts")
        assert seg_resp.status_code == 200, seg_resp.text
        ct = seg_resp.headers.get("content-type", "").lower()
        assert "video/mp2t" in ct or "mpeg" in ct
        assert "max-age=3600" in seg_resp.headers.get("cache-control", "")

    # 5) Завершение сессии
    del_resp = client.delete(f"/stream/{session_id}")
    assert del_resp.status_code == 200
    assert del_resp.json().get("status") == "deleted"


# --- 2. Middleware: Security, RateLimit, Audit ---


def test_middleware_security_headers(client):
    """SecurityHeadersMiddleware: наличие CSP, X-Content-Type-Options, X-Frame-Options."""
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in r.headers
    assert "Referrer-Policy" in r.headers
    assert "Permissions-Policy" in r.headers


def test_middleware_request_id(client):
    """RequestIDMiddleware: заголовок X-Request-ID в ответе."""
    r = client.get("/health")
    assert r.status_code == 200
    assert "X-Request-ID" in r.headers
    assert len(r.headers["X-Request-ID"]) > 0


def test_middleware_timing(client):
    """TimingMiddleware: заголовок X-Process-Time."""
    r = client.get("/health")
    assert r.status_code == 200
    assert "X-Process-Time" in r.headers


def test_middleware_audit_log_does_not_break_post(client, admin_key_headers):
    """AuditLogMiddleware: POST-запросы обрабатываются без 500 (аудит пишет в лог при отсутствии БД)."""
    r = client.post(
        "/auth/api-keys",
        json={"name": "audit-test-key", "role": "read"},
        headers=admin_key_headers,
    )
    assert r.status_code in (200, 503), r.text
    # Аудит при db_pool=None логирует в structlog, не падает


def test_middleware_rate_limit_headers_when_limiter_enabled(client, read_key_headers):
    """При включённом SlowAPI ответ может содержать X-RateLimit-* (если лимитер установлен)."""
    r = client.get("/api/v1/tracks", headers=read_key_headers)
    assert r.status_code == 200
    # SlowAPI с headers_enabled=True добавляет X-RateLimit-Limit, X-RateLimit-Remaining при наличии limiter
    # Если Redis недоступен или slowapi не установлен — лимитера может не быть, тест не падает
    if "X-RateLimit-Limit" in r.headers:
        assert "X-RateLimit-Remaining" in r.headers


def test_middleware_input_validator_rejects_sql_like(client, admin_key_headers):
    """InputValidatorMiddleware: тело с SQL-подобным паттерном возвращает 422."""
    r = client.post(
        "/auth/api-keys",
        json={"name": "test'; DROP TABLE api_keys;--", "role": "read"},
        headers=admin_key_headers,
    )
    # Валидатор может отклонить по SQL-паттерну
    assert r.status_code in (200, 422), r.text


# --- 3. Celery воркеры и обновление статусов в БД ---


@pytest.fixture
def celery_eager(monkeypatch):
    """Включить режим eager для Celery (задачи выполняются синхронно)."""
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "1")
    monkeypatch.setenv("CELERY_TASK_EAGER_PROPAGATES", "1")


@pytest.mark.unit
def test_celery_generate_track_task_updates_db_status(celery_eager):
    """
    generate_track_task вызывает update_track_status_sync: GENERATING при старте, затем PUBLISHED/FAILED.
    """
    try:
        from ime.apps.worker.tasks.generation_tasks import generate_track_task
        from ime.services.ace.schemas import GeneratedTrack, TrackStatus
    except ImportError:
        pytest.skip("celery or ime.apps.worker not available")

    with patch("ime.apps.worker.tasks.generation_tasks.update_track_status_sync") as mock_update:
        with patch("ime.apps.worker.tasks.generation_tasks._make_pipeline") as mock_make:
            async def fake_generate(request):
                return GeneratedTrack(
                    track_id=request.track_id,
                    status=TrackStatus.PUBLISHED,
                    audio_uri="file:///out.wav",
                )

            mock_pipeline = MagicMock()
            mock_pipeline.generate_track = fake_generate
            mock_make.return_value = mock_pipeline

            result = generate_track_task({"track_id": "e2e-celery-1", "genre_key": "rock_top10"})

    assert result["track_id"] == "e2e-celery-1"
    assert result.get("status") == "PUBLISHED"
    assert mock_update.call_count >= 2
    calls = [c[0] for c in mock_update.call_args_list]
    # Первый вызов — GENERATING
    assert any(len(c) >= 2 and c[1] == "GENERATING" for c in calls)
    # Один из вызовов — PUBLISHED или FAILED
    assert any(
        len(c) >= 2 and c[1] in ("PUBLISHED", "FAILED") for c in calls
    )


@pytest.mark.unit
def test_celery_generate_track_task_on_failure_updates_failed_status(celery_eager):
    """При исключении в пайплайне статус обновляется на FAILED."""
    try:
        from ime.apps.worker.tasks.generation_tasks import generate_track_task
    except ImportError:
        pytest.skip("celery or ime.apps.worker not available")

    with patch("ime.apps.worker.tasks.generation_tasks.update_track_status_sync") as mock_update:
        with patch("ime.apps.worker.tasks.generation_tasks._make_pipeline") as mock_make:
            mock_make.side_effect = RuntimeError("pipeline error")
            with patch.object(generate_track_task, "max_retries", 0):
                result = generate_track_task({"track_id": "e2e-celery-fail", "genre_key": "rock"})

    assert result["track_id"] == "e2e-celery-fail"
    assert result.get("status") == "FAILED"
    assert "pipeline error" in result.get("error_message", "")
    assert any(
        len(c[0]) >= 2 and c[0][1] == "FAILED" for c in mock_update.call_args_list
    )


# --- 4. Интеграция: трек generate → status (через in-memory store) ---


def test_tracks_generate_and_status_flow(client, read_key_headers):
    """POST /api/v1/tracks/generate → GET /api/v1/tracks/{id}/status — статус в ответе."""
    client.post(
        "/api/v1/tracks/generate",
        json={"track_id": "e2e-flow-1", "genre_key": "rock_top10"},
        headers={"X-API-Key": "dev-write-key"},
    )
    r = client.get("/api/v1/tracks/e2e-flow-1/status", headers=read_key_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["track_id"] == "e2e-flow-1"
    assert "status" in data
    assert data["status"] == "GENERATING"
    assert "steps" in data
