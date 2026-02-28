"""
PROMPT-22: Схемы для дистрибуции — TrackMetadata, ReleaseMetadata.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field


class TrackMetadata(BaseModel):
    """Метаданные трека из IME (для загрузки в DistroKid)."""
    track_id: str = ""
    title: str = ""
    artist: str = ""
    featuring: str | None = None
    genre_key: str = ""  # IME genre, маппится в DistroKid genre
    release_date: date | None = None
    bpm: int | None = None
    isrc: str | None = None
    lyrics: str | None = None
    ai_disclosure: str = ""
    mp3_path: str = ""
    artwork_path: str = ""
    explicit: bool = False


class ReleaseMetadata(BaseModel):
    """Метаданные релиза для DistroKid (все поля формы загрузки)."""
    title: str = ""
    artist: str = ""
    featuring: str | None = None
    genre: str = ""  # DistroKid genre
    release_date: date = Field(..., description="Дата релиза")
    explicit: bool = False
    mp3_path: str = ""
    artwork_path: str = ""
    lyrics: str | None = None
    ai_disclosure: str = ""
    isrc: str | None = None


class PitchContent(BaseModel):
    """Контент питча для Spotify Editorial (160 символов + метаданные)."""
    description: str = Field(..., max_length=160, description="Питч ровно ≤160 символов")
    primary_genre: str = ""
    secondary_genres: list[str] = Field(default_factory=list, max_length=2)
    mood_tags: list[str] = Field(default_factory=list, max_length=3)
    instruments: list[str] = Field(default_factory=list)
    cultural_moment: str | None = None
