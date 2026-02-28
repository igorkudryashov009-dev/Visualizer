"""
PROMPT-24: SocialAnalyticsCollector — сбор engagement метрик по постам кампании раз в день.
Likes, comments, shares, views, reach через API платформ, сохранение в ClickHouse, корреляции со Spotify стримами.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timezone, timedelta
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    httpx = None  # type: ignore
    HAS_HTTPX = False


def _fetch_instagram_metrics(post_ids: list[str], access_token: str) -> list[dict[str, Any]]:
    """Instagram Graph API — insights по медиа (likes, comments, reach)."""
    if not post_ids or not HAS_HTTPX:
        return []
    out = []
    for pid in post_ids:
        try:
            r = httpx.get(
                f"https://graph.facebook.com/v18.0/{pid}",
                params={"fields": "like_count,comments_count", "access_token": access_token},
                timeout=10,
            )
            if r.status_code == 200:
                out.append({**r.json(), "platform": "instagram"})
        except Exception:
            pass
    return out


def _fetch_tiktok_metrics(post_ids: list[str], access_token: str) -> list[dict[str, Any]]:
    """TikTok API — метрики по видео (views, likes, comments, shares)."""
    if not post_ids or not HAS_HTTPX:
        return []
    out = []
    for pid in post_ids:
        try:
            r = httpx.get(
                "https://open.tiktokapis.com/v2/video/list/",
                headers={"Authorization": f"Bearer {access_token}"},
                json={"filters": {"video_ids": [pid]}},
                timeout=10,
            )
            if r.status_code == 200:
                data = r.json()
                for v in data.get("data", {}).get("videos", []):
                    out.append({**v.get("metrics", {}), "video_id": v.get("id"), "platform": "tiktok"})
        except Exception:
            pass
    return out


class SocialAnalyticsCollector:
    """Раз в день собирает метрики по всем постам кампании трека, пишет в ClickHouse, ищет корреляции с Spotify."""

    def __init__(self, clickhouse_url: str | None = None) -> None:
        self._ch_url = clickhouse_url or os.environ.get("CLICKHOUSE_URL", "http://localhost:8123")

    def collect_metrics(self, track_id: str) -> dict[str, Any]:
        """
        Собирает engagement (likes, comments, shares, views, reach) по постам кампании
        через API Instagram/TikTok/Facebook/Twitter, сохраняет в ClickHouse,
        при наличии данных по Spotify стримам — ищет корреляции.
        """
        try:
            from ime.apps.worker.tasks.db_status import get_sync_engine
            from sqlalchemy import text
            engine = get_sync_engine()
            if not engine:
                return {"track_id": track_id, "collected": 0, "saved": 0}
            with engine.connect() as conn:
                try:
                    rows = conn.execute(
                        text("""
                        SELECT id, platform, COALESCE(external_post_id, '') FROM social_posts_scheduled
                        WHERE track_id = :track_id AND status = 'published'
                        """),
                        {"track_id": track_id},
                    ).fetchall()
                except Exception:
                    rows = conn.execute(
                        text("SELECT id, platform FROM social_posts_scheduled WHERE track_id = :track_id AND status = 'published'"),
                        {"track_id": track_id},
                    ).fetchall()
                    rows = [(r[0], r[1], None) for r in rows]
            if not rows:
                return {"track_id": track_id, "collected": 0, "saved": 0}
            ig_token = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "")
            tiktok_token = os.environ.get("TIKTOK_ACCESS_TOKEN", "")
            all_metrics = []
            for row in rows:
                post_id, platform = row[0], row[1]
                external_id = row[2] if len(row) > 2 and row[2] else None
                if platform == "instagram" and external_id and ig_token:
                    for m in _fetch_instagram_metrics([external_id], ig_token):
                        m["post_id"] = post_id
                        m["track_id"] = track_id
                        all_metrics.append(m)
                elif platform == "tiktok" and external_id and tiktok_token:
                    for m in _fetch_tiktok_metrics([external_id], tiktok_token):
                        m["post_id"] = post_id
                        m["track_id"] = track_id
                        all_metrics.append(m)
            saved = 0
            for m in all_metrics:
                if self._save_to_clickhouse(track_id, m):
                    saved += 1
            spotify_streams = self._get_spotify_streams(track_id)
            if spotify_streams is not None and all_metrics:
                correlation_note = self._correlate_social_spotify(all_metrics, spotify_streams)
            else:
                correlation_note = None
            return {
                "track_id": track_id,
                "collected": len(all_metrics),
                "saved": saved,
                "spotify_streams": spotify_streams,
                "correlation_note": correlation_note,
            }
        except Exception as e:
            logger.exception("social_analytics_collect_failed", track_id=track_id, error=str(e))
            return {"track_id": track_id, "collected": 0, "saved": 0, "error": str(e)}

    def _save_to_clickhouse(self, track_id: str, metrics: dict[str, Any]) -> bool:
        """Сохраняет метрики в ClickHouse (экранирование строк для безопасности)."""
        try:
            if not HAS_HTTPX:
                return False
            track_id_esc = track_id.replace("\\", "\\\\").replace("'", "\\'")
            platform_esc = str(metrics.get("platform", "")).replace("\\", "\\\\").replace("'", "\\'")
            likes = int(metrics.get("like_count", 0) or metrics.get("likes", 0))
            comments = int(metrics.get("comments_count", 0) or metrics.get("comments", 0))
            shares = int(metrics.get("share_count", 0) or metrics.get("shares", 0))
            views = int(metrics.get("play_count", 0) or metrics.get("views", 0))
            reach = int(metrics.get("reach", 0))
            body = (
                f"INSERT INTO social_post_metrics (track_id, platform, ts, likes, comments, shares, views, reach) "
                f"VALUES ('{track_id_esc}', '{platform_esc}', now(), {likes}, {comments}, {shares}, {views}, {reach})"
            )
            r = httpx.post(self._ch_url, content=body, timeout=5)
            return r.status_code == 200
        except Exception:
            return False

    def _get_spotify_streams(self, track_id: str) -> int | None:
        try:
            from ime.apps.worker.tasks.db_status import get_sync_engine
            from sqlalchemy import text
            engine = get_sync_engine()
            if not engine:
                return None
            row = engine.connect().execute(
                text("SELECT total_streams FROM tracks WHERE id = :id"),
                {"id": track_id},
            ).fetchone()
            return int(row[0]) if row and row[0] is not None else None
        except Exception:
            return None

    def _correlate_social_spotify(self, social_metrics: list[dict], spotify_streams: int) -> str | None:
        total_engagement = sum(
            m.get("like_count", 0) + m.get("comments_count", 0) + m.get("play_count", 0)
            for m in social_metrics
        )
        if total_engagement > 0 and spotify_streams > 0:
            return f"Social engagement total {total_engagement}, Spotify streams {spotify_streams}"
        return None
