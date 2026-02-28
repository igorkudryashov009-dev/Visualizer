"""
PROMPT-24: SocialContentGenerator — контент-план релиза D-21..D+30 через Claude API.
Лимиты: Instagram/TikTok 2200, Twitter/X 280, Facebook 63206. Hashtags 15-20 (IG), 3-5 (остальные).
"""
from __future__ import annotations

import json
import os
from datetime import date, timedelta
from typing import Any

import structlog

from .schemas import CampaignDayItem, LIMIT_INSTAGRAM, LIMIT_TIKTOK, LIMIT_TWITTER_X, LIMIT_FACEBOOK

logger = structlog.get_logger(__name__)

try:
    from anthropic import Anthropic
    HAS_ANTHROPIC = True
except ImportError:
    Anthropic = None  # type: ignore
    HAS_ANTHROPIC = False


CAMPAIGN_PROMPT = """You are a music marketing specialist. Create a full release campaign content plan for this track.

Track: title="{title}", artist="{artist}", genre="{genre_key}", release_date="{release_date}".

For each day and platform generate the post text. Respect character limits: Instagram {ig_limit}, TikTok {tiktok_limit}, Twitter/X {twitter_limit}, Facebook {fb_limit}.

Campaign structure:
- D-21: Instagram + TikTok — behind-the-scenes teaser, mysterious tone, NO track name. Text like "Something's coming..."
- D-14: Instagram Story only — 15 sec hook preview vibe, text "Hook drops soon"
- D-7: ALL platforms — official announcement WITH track name, genre, release date, pre-save link. Instagram post + story, TikTok video caption, Twitter/X thread (can be 1 tweet), Facebook post
- D-0: Release Day — "IT'S OUT NOW" on all platforms, streaming links
- D+1: Fan engagement — question to audience, call to save the track
- D+7: Milestone post (assume streams > 50K) — celebration
- D+14: Playlist placement thanks post (assume we got placement)
- D+30: Thank you post with overall stream stats

Hashtags: for Instagram generate 15-20 genre/release hashtags. For TikTok, Twitter, Facebook generate 3-5 each.

Respond with a single JSON object (no markdown):
{
  "days": [
    { "day_offset": -21, "platform": "instagram", "post_type": "post", "content": "...", "hashtags": ["..."] },
    { "day_offset": -21, "platform": "tiktok", "post_type": "post", "content": "...", "hashtags": ["..."] },
    { "day_offset": -14, "platform": "instagram", "post_type": "story", "content": "Hook drops soon", "hashtags": [] },
    { "day_offset": -7, "platform": "instagram", "post_type": "post", "content": "...", "hashtags": ["..."] },
    { "day_offset": -7, "platform": "instagram", "post_type": "story", "content": "...", "hashtags": [] },
    { "day_offset": -7, "platform": "tiktok", "post_type": "post", "content": "...", "hashtags": ["..."] },
    { "day_offset": -7, "platform": "twitter", "post_type": "post", "content": "... (max 280 chars)", "hashtags": ["..."] },
    { "day_offset": -7, "platform": "facebook", "post_type": "post", "content": "...", "hashtags": ["..."] },
    { "day_offset": 0, "platform": "instagram", "post_type": "post", "content": "IT'S OUT NOW ...", "hashtags": ["..."] },
    { "day_offset": 0, "platform": "tiktok", "post_type": "post", "content": "...", "hashtags": ["..."] },
    { "day_offset": 0, "platform": "twitter", "post_type": "post", "content": "...", "hashtags": ["..."] },
    { "day_offset": 0, "platform": "facebook", "post_type": "post", "content": "...", "hashtags": ["..."] },
    { "day_offset": 1, "platform": "instagram", "post_type": "post", "content": "... (fan question)", "hashtags": ["..."] },
    { "day_offset": 7, "platform": "instagram", "post_type": "post", "content": "... (50K milestone)", "hashtags": ["..."] },
    { "day_offset": 14, "platform": "instagram", "post_type": "post", "content": "... (playlist thanks)", "hashtags": ["..."] },
    { "day_offset": 30, "platform": "instagram", "post_type": "post", "content": "... (thank you + stats)", "hashtags": ["..."] }
  ]
}
Trim content to platform limits. Instagram/TikTok max 2200, Twitter 280, Facebook 63206.
"""


def _truncate(content: str, platform: str) -> str:
    limit = LIMIT_INSTAGRAM
    if platform == "twitter":
        limit = LIMIT_TWITTER_X
    elif platform == "facebook":
        limit = LIMIT_FACEBOOK
    elif platform in ("instagram", "tiktok"):
        limit = LIMIT_INSTAGRAM
    return content[:limit] if len(content) > limit else content


class SocialContentGenerator:
        """Генерирует полный контент-план релиза от D-21 до D+30 через Claude (claude-sonnet-4-5)."""

    def __init__(self, model: str = "claude-sonnet-4-5-20250514", api_key: str | None = None) -> None:
        self._model = model
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self._client: Any = None
        if HAS_ANTHROPIC and self._api_key:
            self._client = Anthropic(api_key=self._api_key)

    def generate_campaign(self, track: dict[str, Any] | Any) -> list[CampaignDayItem]:
        """
        Создаёт контент-план от D-21 до D+30. Для каждого дня и платформы генерирует пост
        через Claude с учётом лимитов и типа контента (teaser, announcement, release, engagement, milestone, thanks).
        """
        t = track if isinstance(track, dict) else (getattr(track, "model_dump", lambda: {})() or {})
        title = t.get("title", "Track")
        artist = t.get("artist", "Artist")
        genre = t.get("genre_key", "rock")
        release_date = t.get("release_date") or date.today()
        if isinstance(release_date, str):
            release_date = date.fromisoformat(release_date)
        release_str = str(release_date)

        if not self._client:
            return self._fallback_campaign(title, artist, genre, release_str)

        prompt = CAMPAIGN_PROMPT.format(
            title=title,
            artist=artist,
            genre_key=genre,
            release_date=release_str,
            ig_limit=LIMIT_INSTAGRAM,
            tiktok_limit=LIMIT_TIKTOK,
            twitter_limit=LIMIT_TWITTER_X,
            fb_limit=LIMIT_FACEBOOK,
        )
        try:
            msg = self._client.messages.create(
                model=self._model,
                max_tokens=8192,
                messages=[{"role": "user", "content": prompt}],
            )
            text = msg.content[0].text if msg.content else ""
            for block in text.split("```"):
                block = block.strip()
                if block.startswith("json") or block.startswith("{"):
                    if block.startswith("json"):
                        block = block[4:].strip()
                    data = json.loads(block)
                    items = []
                    for d in data.get("days", []):
                        content = _truncate((d.get("content") or ""), d.get("platform", "instagram"))
                        items.append(CampaignDayItem(
                            platform=d.get("platform", "instagram"),
                            day_offset=int(d.get("day_offset", 0)),
                            content=content,
                            hashtags=d.get("hashtags", [])[:20] if d.get("platform") == "instagram" else d.get("hashtags", [])[:5],
                            post_type=d.get("post_type", "post"),
                        ))
                    return items
        except Exception as e:
            logger.warning("social_campaign_generate_failed", error=str(e))
        return self._fallback_campaign(title, artist, genre, release_str)

    def _fallback_campaign(self, title: str, artist: str, genre: str, release_str: str) -> list[CampaignDayItem]:
        out = [
            CampaignDayItem(platform="instagram", day_offset=-21, content="Something's coming... 🔜", post_type="post", hashtags=[]),
            CampaignDayItem(platform="tiktok", day_offset=-21, content="Something's coming...", post_type="post", hashtags=[]),
            CampaignDayItem(platform="instagram", day_offset=-14, content="Hook drops soon", post_type="story", hashtags=[]),
            CampaignDayItem(platform="instagram", day_offset=-7, content=f"{title} by {artist} — out {release_str}. Pre-save in bio.", post_type="post", hashtags=[genre, "newmusic", "presave"]),
            CampaignDayItem(platform="tiktok", day_offset=-7, content=f"New single {title} drops {release_str}. Pre-save link in bio.", post_type="post", hashtags=[genre]),
            CampaignDayItem(platform="twitter", day_offset=-7, content=f"{title} by {artist} drops {release_str}. Pre-save: [link]", post_type="post", hashtags=["#newmusic"]),
            CampaignDayItem(platform="facebook", day_offset=-7, content=f"Official announcement: {title} by {artist}. Release date: {release_str}. Pre-save now.", post_type="post", hashtags=[]),
            CampaignDayItem(platform="instagram", day_offset=0, content="IT'S OUT NOW 🎵 Link in bio to stream.", post_type="post", hashtags=[genre, "newmusic"]),
            CampaignDayItem(platform="tiktok", day_offset=0, content="IT'S OUT NOW. Stream link in bio.", post_type="post", hashtags=[]),
            CampaignDayItem(platform="twitter", day_offset=0, content="IT'S OUT NOW. Stream: [link]", post_type="post", hashtags=[]),
            CampaignDayItem(platform="instagram", day_offset=1, content="What's your favorite moment in the track? Save it if you haven't yet.", post_type="post", hashtags=[]),
            CampaignDayItem(platform="instagram", day_offset=7, content="50K streams — thank you! 🙏", post_type="post", hashtags=[]),
            CampaignDayItem(platform="instagram", day_offset=14, content="So grateful for the playlist love. Thank you.", post_type="post", hashtags=[]),
            CampaignDayItem(platform="instagram", day_offset=30, content="Thank you for an amazing first month. Here's to more.", post_type="post", hashtags=[]),
        ]
        return out
