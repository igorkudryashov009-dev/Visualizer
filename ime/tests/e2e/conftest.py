# Pytest: корень ime в path для импорта apps.api, ime.apps.worker
import sys
import os
import time

_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if _root not in sys.path:
    sys.path.insert(0, _root)

import pytest
from fastapi.testclient import TestClient

try:
    from apps.api.main import create_app
except ImportError:
    from ime.apps.api.main import create_app

try:
    from apps.ise.streaming.hls_server import get_pool, _sessions
    from apps.ise.schemas import Segment
except ImportError:
    from ime.apps.ise.streaming.hls_server import get_pool, _sessions
    from ime.apps.ise.schemas import Segment

pytest_plugins = ["pytest_asyncio"]


@pytest.fixture
def app():
    """Полное приложение FastAPI с middleware и роутерами."""
    return create_app()


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def admin_key_headers():
    """Заголовок X-API-Key с ролью admin (dev fallback при отсутствии БД)."""
    return {"X-API-Key": "dev-admin-key"}


@pytest.fixture
def read_key_headers():
    return {"X-API-Key": "dev-read-key"}


@pytest.fixture
def write_key_headers():
    return {"X-API-Key": "dev-write-key"}


@pytest.fixture
def pool_with_segments():
    """Пул с сегментами для жанра rock — для получения HLS сегментов."""
    pool = get_pool()
    t = time.time()
    for i in range(3):
        seg = Segment(
            segment_id=f"e2e_seg_{i}",
            track_id=f"e2e_track_{i}",
            genre="rock",
            key="C",
            bpm=120,
            energy=0.5,
            quality_score=8.0,
            rotation_score=500,
            duration_sec=10,
            audio_uri="",
            added_at=t,
        )
        pool.add_segment(seg)
    yield pool
    pool._segments[:] = [s for s in pool._segments if not s.segment_id.startswith("e2e_seg_")]
    pool._used_at.clear()


# --- PROMPT-25: E2E fixtures для полного пайплайна ---


@pytest.fixture
async def async_client(app):
    """Тестовый API клиент (httpx.AsyncClient) для E2E."""
    try:
        import httpx
        from httpx import ASGITransport
        transport = ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    except ImportError:
        pytest.skip("httpx not installed")


@pytest.fixture
def test_db_engine():
    """Тестовая БД (отдельная schema или in-memory). При отсутствии — None, тесты скипают."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        engine = get_sync_engine()
        if engine is None:
            return None
        return engine
    except Exception:
        return None


@pytest.fixture
def test_minio_bucket():
    """Тестовый MinIO bucket. При отсутствии MinIO — None."""
    import os
    bucket = os.environ.get("E2E_MINIO_BUCKET", "ime-e2e-tracks")
    try:
        from minio import Minio
        endpoint = os.environ.get("MINIO_ENDPOINT", "localhost:9000").replace("https://", "").replace("http://", "").split("/")[0]
        client = Minio(endpoint, access_key=os.environ.get("MINIO_ACCESS_KEY", "minioadmin"), secret_key=os.environ.get("MINIO_SECRET_KEY", "minioadmin"), secure=False)
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
        return bucket
    except Exception:
        return None


@pytest.fixture
def kafka_consumer_for_tracks_generated():
    """Тестовый Kafka consumer для топика tracks.generated. При отсутствии Kafka — None."""
    try:
        import os
        from kafka import KafkaConsumer
        bootstrap = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
        consumer = KafkaConsumer(
            "tracks.generated",
            bootstrap_servers=bootstrap.split(","),
            auto_offset_reset="latest",
            consumer_timeout_ms=10000,
        )
        yield consumer
        consumer.close()
    except Exception:
        yield None
