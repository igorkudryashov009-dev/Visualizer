"""
PROMPT-24: Схемы для social — лимиты символов, запланированный пост.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

# Лимиты символов по платформам
LIMIT_INSTAGRAM = 2200
LIMIT_TIKTOK = 2200
LIMIT_TWITTER_X = 280
LIMIT_FACEBOOK = 63206


class ScheduledPost(BaseModel):
    """Один запланированный пост в календаре."""
    track_id: str = ""
    platform: str = ""  # instagram, tiktok, twitter, facebook
    day_offset: int = 0  # D-21 .. D+30
    scheduled_at: datetime | None = None
    content: str = ""
    hashtags: list[str] = Field(default_factory=list)
    media_path: str | None = None
    post_type: str = "post"  # post, story, reel
    status: str = "pending"  # pending, published, failed


class CampaignDayItem(BaseModel):
    """Элемент контент-плана на один день/платформу (результат генератора)."""
    platform: str = ""
    day_offset: int = 0
    content: str = ""
    hashtags: list[str] = Field(default_factory=list)
    media_path: str | None = None
    post_type: str = "post"
