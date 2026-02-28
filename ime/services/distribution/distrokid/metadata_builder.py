"""
PROMPT-22: ReleaseMetadataBuilder — сбор ReleaseMetadata из TrackMetadata.
Дата релиза: track.release_date или current_date + 7 дней.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..schemas import TrackMetadata, ReleaseMetadata

# Маппинг IME жанров в DistroKid жанры
GENRE_MAP: dict[str, str] = {
    "rock": "rock",
    "rock_top10": "rock",
    "fusion": "jazz",
    "indie_folk_jazz": "folk",
    "folk": "folk",
    "jazz": "jazz",
    "pop": "pop",
    "electronic": "electronic",
    "hip_hop": "hip hop",
    "classical": "classical",
}


class ReleaseMetadataBuilder:
    """Строит ReleaseMetadata из TrackMetadata с валидацией."""

    @staticmethod
    def _release_date(track: TrackMetadata) -> date:
        """Если track.release_date задана — использовать, иначе current_date + 7 дней."""
        if track.release_date:
            return track.release_date
        return date.today() + timedelta(days=7)

    @staticmethod
    def _genre(genre_key: str) -> str:
        """Маппинг IME genre_key в DistroKid genre."""
        key = genre_key.split("_")[0] if "_" in genre_key else genre_key
        return GENRE_MAP.get(genre_key, GENRE_MAP.get(key, "rock"))

    @classmethod
    def build(cls, track: TrackMetadata) -> ReleaseMetadata:
        """Создаёт ReleaseMetadata из TrackMetadata."""
        release_date = cls._release_date(track)
        genre = cls._genre(track.genre_key)
        ai_disclosure = (track.ai_disclosure or "").strip() or "AI-assisted composition and production (IME pipeline)."
        return ReleaseMetadata(
            title=track.title or track.track_id,
            artist=track.artist,
            featuring=track.featuring,
            genre=genre,
            release_date=release_date,
            explicit=track.explicit,
            mp3_path=track.mp3_path,
            artwork_path=track.artwork_path,
            lyrics=track.lyrics,
            ai_disclosure=ai_disclosure,
            isrc=track.isrc,
        )

    @staticmethod
    def validate(metadata: ReleaseMetadata) -> list[str]:
        """Проверяет обязательные поля. Возвращает список ошибок (пусто — OK)."""
        errors: list[str] = []
        if not (metadata.title or "").strip():
            errors.append("title is required")
        if not (metadata.artist or "").strip():
            errors.append("artist is required")
        if not (metadata.genre or "").strip():
            errors.append("genre is required")
        if not metadata.release_date:
            errors.append("release_date is required")
        if not (metadata.mp3_path or "").strip():
            errors.append("mp3_path is required")
        if not (metadata.artwork_path or "").strip():
            errors.append("artwork_path is required")
        if not (metadata.ai_disclosure or "").strip():
            errors.append("ai_disclosure is required for AI-generated content")
        return errors
