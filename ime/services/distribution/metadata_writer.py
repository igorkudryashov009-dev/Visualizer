"""
PROMPT-22: AudioMetadataTagger — запись ID3 тегов в MP3 через mutagen.
TIT2, TPE1, TALB, TCON, TBPM, TDRC, TSRC, COMM (AI disclosure), TXXX:AI_GENERATED, APIC artwork.
"""
from __future__ import annotations

import os
from typing import Any

import structlog

from .schemas import TrackMetadata

logger = structlog.get_logger(__name__)

try:
    from mutagen.mp3 import MP3
    from mutagen.id3 import ID3, TIT2, TPE1, TALB, TCON, TBPM, TDRC, TSRC, COMM, TXXX, APIC
    HAS_MUTAGEN = True
except ImportError:
    MP3 = None  # type: ignore
    ID3 = None  # type: ignore
    TIT2 = TPE1 = TALB = TCON = TBPM = TDRC = TSRC = COMM = TXXX = APIC = None  # type: ignore
    HAS_MUTAGEN = False


class AudioMetadataTagger:
    """Записывает ID3 теги в MP3: title, artist, album, genre, bpm, year, ISRC, comment (AI disclosure), APIC."""

    def tag_file(self, audio_path: str, track: TrackMetadata) -> bool:
        """
        Записывает в audio_path теги: TIT2 (title), TPE1 (artist), TALB (album = title для синглов),
        TCON (genre), TBPM (bpm строка), TDRC (year), TSRC (ISRC), COMM (AI disclosure),
        TXXX:AI_GENERATED = True, APIC (artwork).
        """
        if not HAS_MUTAGEN:
            logger.warning("mutagen_not_installed")
            return False
        if not os.path.isfile(audio_path):
            logger.warning("audio_file_not_found", path=audio_path)
            return False
        try:
            audio = MP3(audio_path, ID3=ID3)
            try:
                audio.add_tags()
            except Exception:
                pass
            tags = audio.tags
            if tags is None:
                tags = ID3()
                audio.tags = tags
            title = (track.title or track.track_id or "").strip() or "Unknown"
            artist = (track.artist or "").strip() or "Unknown"
            tags.add(TIT2(encoding=3, text=title))
            tags.add(TPE1(encoding=3, text=artist))
            tags.add(TALB(encoding=3, text=title))
            genre = (track.genre_key or "Other").replace("_", " ").title()
            tags.add(TCON(encoding=3, text=genre))
            if track.bpm is not None:
                tags.add(TBPM(encoding=3, text=str(track.bpm)))
            if track.release_date:
                tags.add(TDRC(encoding=3, text=str(track.release_date.year)))
            if track.isrc:
                tags.add(TSRC(encoding=3, text=track.isrc))
            ai_comment = (track.ai_disclosure or "AI-assisted production.").strip()
            tags.add(COMM(encoding=3, lang="eng", desc="", text=ai_comment))
            tags.add(TXXX(encoding=3, desc="AI_GENERATED", text="True"))
            if track.artwork_path and os.path.isfile(track.artwork_path):
                with open(track.artwork_path, "rb") as f:
                    art_data = f.read()
                mime = "image/jpeg" if track.artwork_path.lower().endswith((".jpg", ".jpeg")) else "image/png"
                tags.add(APIC(encoding=3, mime=mime, type=3, desc="", data=art_data))
            audio.save()
            logger.info("id3_tags_written", path=audio_path, title=title)
            return True
        except Exception as e:
            logger.warning("id3_tag_failed", path=audio_path, error=str(e))
            return False
