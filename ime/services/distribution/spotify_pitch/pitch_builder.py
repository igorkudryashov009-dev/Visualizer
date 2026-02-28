"""
PROMPT-23: SpotifyPitchBuilder — генерация питча через Anthropic (claude-sonnet-4-5).
Формула: [Unique Sound] + [Emotional Hook] + [Target Audience] + [Perfect Moment]. Ровно ≤160 символов.
"""
from __future__ import annotations

import os
from typing import Any

import structlog

from ..schemas import TrackMetadata, PitchContent

logger = structlog.get_logger(__name__)

PITCH_MAX_CHARS = 160

# Предустановленные инструменты Spotify (подмножество для выбора)
SPOTIFY_INSTRUMENTS = [
    "guitar", "bass", "drums", "piano", "synth", "strings", "vocals",
    "electronic", "acoustic", "brass", "percussion", "organ", "samples",
]

# Жанры и mood теги для выбора
SPOTIFY_GENRES = [
    "rock", "pop", "indie", "alternative", "electronic", "hip-hop", "r&b",
    "folk", "singer-songwriter", "jazz", "classical", "metal", "punk", "country",
]
SPOTIFY_MOODS = [
    "energetic", "chill", "uplifting", "dark", "romantic", "party", "focus",
    "workout", "sleep", "road trip", "melancholic", "euphoric", "aggressive",
]

try:
    from anthropic import Anthropic
    HAS_ANTHROPIC = True
except ImportError:
    Anthropic = None  # type: ignore
    HAS_ANTHROPIC = False


PITCH_PROMPT = """You are a music marketing specialist. Create a pitch for the Spotify Editorial team for this track.

Track info:
- Title: {title}
- Artist: {artist}
- Genre key: {genre_key}
- BPM: {bpm}

Rules:
1. The pitch description MUST be exactly 160 characters or fewer. Count carefully. No more than 160.
2. Use this formula: [Unique Sound] + [Emotional Hook] + [Target Audience] + [Perfect Moment].
3. Example: "Explosive alt-rock anthem with stadium-ready hooks perfect for workout playlists and late-night drives. Imagine Dragons meets Muse."

Respond in JSON only, no markdown:
{{
  "description": "<exactly 160 chars or fewer>",
  "primary_genre": "<one from: rock, pop, indie, alternative, electronic, hip-hop, r&b, folk, singer-songwriter, jazz, metal, punk, country>",
  "secondary_genres": ["<genre1>", "<genre2>"],
  "mood_tags": ["<mood1>", "<mood2>", "<mood3>"],
  "instruments": ["<instrument1>", "<instrument2>", ...],
  "cultural_moment": "<e.g. summer anthem, back to school, or null if not relevant>"
}}
Instruments must be from: guitar, bass, drums, piano, synth, strings, vocals, electronic, acoustic, brass, percussion, organ, samples.
Mood tags from: energetic, chill, uplifting, dark, romantic, party, focus, workout, road trip, melancholic, euphoric, aggressive.
"""


class SpotifyPitchBuilder:
    """Строит PitchContent для трека через Anthropic API."""

    def __init__(self, model: str = "claude-sonnet-4-5-20250514", api_key: str | None = None) -> None:
        self._model = model
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self._client: Any = None
        if HAS_ANTHROPIC and self._api_key:
            self._client = Anthropic(api_key=self._api_key)

    def build_pitch(self, track: TrackMetadata | dict[str, Any]) -> PitchContent | None:
        """
        Создаёт PitchContent: вызывает Anthropic с промптом по формуле
        [Unique Sound] + [Emotional Hook] + [Target Audience] + [Perfect Moment], 160 символов.
        Выбирает primary genre, 2 secondary, 3 mood, инструменты из словаря, cultural_moment при актуальности.
        """
        if not self._client:
            logger.warning("anthropic_not_configured")
            return self._fallback_pitch(track)
        t = track if isinstance(track, dict) else track.model_dump()
        title = t.get("title") or t.get("track_id", "Track")
        artist = t.get("artist", "Artist")
        genre_key = t.get("genre_key", "rock")
        bpm = t.get("bpm") or 120
        prompt = PITCH_PROMPT.format(
            title=title,
            artist=artist,
            genre_key=genre_key,
            bpm=bpm,
        )
        try:
            msg = self._client.messages.create(
                model=self._model,
                max_tokens=512,
                messages=[{"role": "user", "content": prompt}],
            )
            text = msg.content[0].text if msg.content else ""
            import json
            for block in text.split("```"):
                block = block.strip()
                if block.startswith("json") or block.startswith("{"):
                    if block.startswith("json"):
                        block = block[4:].strip()
                    data = json.loads(block)
                    desc = (data.get("description") or "").strip()[:PITCH_MAX_CHARS]
                    return PitchContent(
                        description=desc,
                        primary_genre=(data.get("primary_genre") or "rock").strip(),
                        secondary_genres=(data.get("secondary_genres") or [])[:2],
                        mood_tags=(data.get("mood_tags") or [])[:3],
                        instruments=[x for x in (data.get("instruments") or []) if x in SPOTIFY_INSTRUMENTS][:8],
                        cultural_moment=data.get("cultural_moment") or None,
                    )
        except Exception as e:
            logger.warning("anthropic_pitch_failed", error=str(e))
        return self._fallback_pitch(track)

    def _fallback_pitch(self, track: TrackMetadata | dict[str, Any]) -> PitchContent:
        """Питч без API по умолчанию."""
        t = track if isinstance(track, dict) else track.model_dump()
        title = t.get("title") or t.get("track_id", "Track")
        genre_key = (t.get("genre_key") or "rock").split("_")[0]
        desc = f"{title} — {genre_key} track with strong hooks for playlists and drives. Perfect for discovery."
        return PitchContent(
            description=desc[:PITCH_MAX_CHARS],
            primary_genre=genre_key or "rock",
            secondary_genres=[],
            mood_tags=["energetic", "uplifting"],
            instruments=["guitar", "drums", "vocals"],
            cultural_moment=None,
        )

    @staticmethod
    def validate_pitch(content: PitchContent) -> list[str]:
        """Проверяет character count ≤ 160. Возвращает список ошибок."""
        errors: list[str] = []
        if len(content.description) > PITCH_MAX_CHARS:
            errors.append(f"description must be ≤{PITCH_MAX_CHARS} characters, got {len(content.description)}")
        if not content.primary_genre:
            errors.append("primary_genre is required")
        return errors
