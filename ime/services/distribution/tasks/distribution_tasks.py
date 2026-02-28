"""
PROMPT-22: Celery задача auto_publish_track — условия публикации, DistroKidUploader,
теггирование, обновление isrc/platforms, Slack при успехе.
"""
from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Any

import structlog

from ime.apps.worker.celery_app import app
from ime.services.distribution.schemas import TrackMetadata
from ime.services.distribution.distrokid.metadata_builder import ReleaseMetadataBuilder
from ime.services.distribution.distrokid.distrokid_uploader import DistroKidUploader
from ime.services.distribution.metadata_writer import AudioMetadataTagger
from ime.services.distribution.isrc_manager import ISRCManager

logger = structlog.get_logger(__name__)


def _load_track_from_db(track_id: str) -> dict[str, Any] | None:
    """Загружает трек из PostgreSQL (поля для дистрибуции и пути к файлам)."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        engine = get_sync_engine()
        if engine is None:
            return None
        with engine.connect() as conn:
            row = conn.execute(
                text("""
                SELECT id, auto_publish, quality_gate_passed, release_date
                FROM tracks WHERE id = :id
                """),
                {"id": track_id},
            ).fetchone()
        if not row:
            return None
        out = {
            "id": row[0],
            "auto_publish": row[1],
            "quality_gate_passed": row[2],
            "release_date": row[3],
            "title": row[0],
            "artist": "IME Artist",
            "featuring": None,
            "genre_key": "rock",
            "bpm": None,
            "lyrics": None,
            "ai_disclosure": "AI-assisted composition and production.",
            "audio_paths": {},
            "master_path": "",
            "artwork_path": "",
        }
        try:
            with engine.connect() as conn2:
                r2 = conn2.execute(
                    text("SELECT title, artist, genre_key, audio_paths FROM tracks WHERE id = :id"),
                    {"id": track_id},
                ).fetchone()
                if r2:
                    out["title"] = r2[0] or out["title"]
                    out["artist"] = r2[1] or out["artist"]
                    out["genre_key"] = r2[2] or out["genre_key"]
                    if r2[3]:
                        out["audio_paths"] = r2[3] if isinstance(r2[3], dict) else {}
        except Exception:
            pass
        return out
    except Exception as e:
        logger.warning("load_track_failed", track_id=track_id, error=str(e))
        return None


def _track_to_metadata(row: dict[str, Any], isrc: str | None) -> TrackMetadata:
    """Собирает TrackMetadata из строки БД и путей к файлам."""
    audio_paths = row.get("audio_paths") or {}
    if isinstance(audio_paths, str):
        import json
        try:
            audio_paths = json.loads(audio_paths)
        except Exception:
            audio_paths = {}
    mp3_path = (audio_paths.get("mp3_320kbps") or row.get("master_path") or "").strip()
    if mp3_path and not Path(mp3_path).is_file():
        mp3_path = ""
    artwork_path = (row.get("artwork_path") or "").strip()
    if artwork_path and not Path(artwork_path).is_file():
        artwork_path = ""
    return TrackMetadata(
        track_id=row.get("id", ""),
        title=row.get("title") or row.get("id", ""),
        artist=row.get("artist") or "IME Artist",
        featuring=row.get("featuring"),
        genre_key=row.get("genre_key") or "rock",
        release_date=row.get("release_date"),
        bpm=row.get("bpm"),
        isrc=isrc,
        lyrics=row.get("lyrics"),
        ai_disclosure=row.get("ai_disclosure") or "AI-assisted composition and production.",
        mp3_path=mp3_path,
        artwork_path=artwork_path,
        explicit=False,
    )


def _update_track_platforms(track_id: str, isrc: str | None, platforms: list[str]) -> None:
    """Обновляет track.isrc и track.platforms в PostgreSQL."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        import json
        engine = get_sync_engine()
        if engine is None:
            return
        with engine.begin() as conn:
            conn.execute(
                text("""
                UPDATE tracks SET isrc = :isrc, platforms = :platforms, updated_at = NOW()
                WHERE id = :id
                """),
                {"id": track_id, "isrc": isrc or "", "platforms": json.dumps(platforms)},
            )
    except Exception as e:
        logger.warning("update_track_platforms_failed", track_id=track_id, error=str(e))


@app.task(
    name="ime.services.distribution.tasks.distribution_tasks.auto_publish_track",
    queue="processing",
    soft_time_limit=300,
    time_limit=360,
)
def auto_publish_track(track_id: str) -> dict[str, Any]:
    """
    Проверяет условия публикации, выдаёт ISRC, теггирует MP3, запускает DistroKidUploader,
    обновляет track.isrc и track.platforms, отправляет Slack при успехе.
    """
    try:
        from ime.libs.shared.slack_notifier import SlackNotifier
    except ImportError:
        SlackNotifier = None  # type: ignore

    try:
        row = _load_track_from_db(track_id)
        if not row:
            return {"track_id": track_id, "published": False, "reason": "track_not_found"}
        if not row.get("auto_publish"):
            return {"track_id": track_id, "published": False, "reason": "auto_publish_false"}
        if not row.get("quality_gate_passed"):
            return {"track_id": track_id, "published": False, "reason": "qg_not_passed"}
        today = date.today()
        release_date = row.get("release_date")
        if release_date and release_date > today:
            return {"track_id": track_id, "published": False, "reason": "release_date_future"}

        isrc_manager = ISRCManager()
        isrc = isrc_manager.issue_isrc(track_id)
        track_meta = _track_to_metadata(row, isrc)
        if not track_meta.mp3_path:
            return {"track_id": track_id, "published": False, "reason": "no_mp3_path"}

        release_meta = ReleaseMetadataBuilder.build(track_meta)
        errors = ReleaseMetadataBuilder.validate(release_meta)
        if errors:
            return {"track_id": track_id, "published": False, "reason": "validation_failed", "errors": errors}

        tagger = AudioMetadataTagger()
        tagger.tag_file(track_meta.mp3_path, track_meta)

        uploader = DistroKidUploader()
        loop = asyncio.new_event_loop()
        try:
            returned_isrc = loop.run_until_complete(uploader.upload_track(track_meta, release_meta))
        finally:
            loop.close()
        if not returned_isrc:
            returned_isrc = isrc
        _update_track_platforms(track_id, returned_isrc, ["distrokid"])

        if SlackNotifier:
            notifier = SlackNotifier()
            notifier.notify(
                message=f"Track *{track_meta.title}* uploaded to DistroKid. ISRC: `{returned_isrc}`",
                level="info",
                track_id=track_id,
                title="DistroKid upload success",
            )
        logger.info("auto_publish_track_done", track_id=track_id, isrc=returned_isrc)
        return {"track_id": track_id, "published": True, "isrc": returned_isrc}
    except Exception as exc:
        logger.exception("auto_publish_track_failed", track_id=track_id, error=str(exc))
        return {"track_id": track_id, "published": False, "error": str(exc)}
