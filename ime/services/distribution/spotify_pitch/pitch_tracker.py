"""
PROMPT-23: PitchTracker — проверка результатов питчей через Spotify API.
Еженедельно: для pending питчей проверка GET /playlists/{id}/tracks, обновление accepted/rejected, Slack при accepted.

Таблица spotify_pitches: track_id (PK), status, scheduled_at, submitted_at, updated_at.
tracks.spotify_uri — URI трека в Spotify после дистрибуции.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timezone, timedelta
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

DAYS_AFTER_RELEASE_TO_REJECT = 14

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    httpx = None  # type: ignore
    HAS_HTTPX = False


def _get_spotify_client() -> Any:
    """Spotify API client (OAuth token из env или client credentials)."""
    token = os.environ.get("SPOTIFY_ACCESS_TOKEN", "")
    if token:
        return {"token": token}
    client_id = os.environ.get("SPOTIFY_CLIENT_ID", "")
    client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET", "")
    if not client_id or not client_secret or not HAS_HTTPX:
        return None
    try:
        r = httpx.post(
            "https://accounts.spotify.com/api/token",
            data={"grant_type": "client_credentials"},
            auth=(client_id, client_secret),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10,
        )
        if r.status_code == 200:
            return {"token": r.json().get("access_token")}
    except Exception as e:
        logger.warning("spotify_token_failed", error=str(e))
    return None


def _playlist_contains_track(playlist_id: str, track_uri: str, client: dict) -> bool:
    """GET /playlists/{id}/tracks и проверка наличия track_uri в items."""
    if not client.get("token") or not HAS_HTTPX:
        return False
    try:
        url = f"https://api.spotify.com/v1/playlists/{playlist_id}/tracks"
        r = httpx.get(
            url,
            headers={"Authorization": f"Bearer {client['token']}"},
            params={"limit": 100, "offset": 0},
            timeout=15,
        )
        if r.status_code != 200:
            return False
        data = r.json()
        for item in (data.get("items") or []):
            t = item.get("track") or {}
            if (t.get("uri") or "").strip() == track_uri:
                return True
        total = data.get("total", 0)
        offset = 100
        while offset < total:
            r2 = httpx.get(url, headers={"Authorization": f"Bearer {client['token']}"}, params={"limit": 100, "offset": offset}, timeout=15)
            if r2.status_code != 200:
                break
            for item in (r2.json().get("items") or []):
                t = item.get("track") or {}
                if (t.get("uri") or "").strip() == track_uri:
                    return True
            offset += 100
    except Exception as e:
        logger.warning("playlist_tracks_failed", playlist_id=playlist_id, error=str(e))
    return False


class PitchTracker:
    """
    Проверяет для треков с pending питчами — попали ли в Editorial плейлисты.
    Обновляет статус: accepted (в плейлисте) / rejected (14 дней после релиза и не попал).
    При accepted — Slack с деталями.
    """

    def __init__(self, editorial_playlist_ids: list[str] | None = None) -> None:
        self._playlist_ids = editorial_playlist_ids or os.environ.get("SPOTIFY_EDITORIAL_PLAYLIST_IDS", "").strip().split(",")
        self._playlist_ids = [x.strip() for x in self._playlist_ids if x.strip()]

    def check_pitch_results(self) -> dict[str, Any]:
        """
        Запускается еженедельно через Celery Beat. Для всех pending питчей:
        проверка через Spotify API (GET playlists/{id}/tracks), обновление accepted/rejected.
        При accepted — Slack уведомление.
        """
        try:
            from ime.apps.worker.tasks.db_status import get_sync_engine
            from sqlalchemy import text
            engine = get_sync_engine()
            if engine is None:
                return {"checked": 0, "accepted": 0, "rejected": 0}
            client = _get_spotify_client()
            today = date.today()
            cutoff_reject = today - timedelta(days=DAYS_AFTER_RELEASE_TO_REJECT)
            with engine.connect() as conn:
                try:
                    rows = conn.execute(
                        text("""
                        SELECT sp.track_id, sp.submitted_at, t.release_date, t.spotify_uri
                        FROM spotify_pitches sp
                        JOIN tracks t ON t.id = sp.track_id
                        WHERE sp.status = 'pending'
                        """)
                    ).fetchall()
                except Exception:
                    rows = []
            accepted = 0
            rejected = 0
            for row in rows:
                track_id, submitted_at, release_date, spotify_uri = row[0], row[1], row[2], row[3]
                if not spotify_uri:
                    continue
                found = False
                playlist_id = None
                for pid in self._playlist_ids:
                    if _playlist_contains_track(pid, spotify_uri, client or {}):
                        found = True
                        playlist_id = pid
                        break
                if found:
                    playlist_id = pid  # первый плейлист, где нашли
                    self._set_pitch_status(track_id, "accepted")
                    accepted += 1
                    self._notify_accepted(track_id, spotify_uri, playlist_id=playlist_id)
                elif release_date and release_date <= cutoff_reject:
                    self._set_pitch_status(track_id, "rejected")
                    rejected += 1
            return {"checked": len(rows), "accepted": accepted, "rejected": rejected}
        except Exception as e:
            logger.exception("check_pitch_results_failed", error=str(e))
            return {"checked": 0, "accepted": 0, "rejected": 0, "error": str(e)}

    def _set_pitch_status(self, track_id: str, status: str) -> None:
        try:
            from ime.apps.worker.tasks.db_status import get_sync_engine
            from sqlalchemy import text
            engine = get_sync_engine()
            if engine is None:
                return
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE spotify_pitches SET status = :status, updated_at = NOW() WHERE track_id = :track_id"),
                    {"status": status, "track_id": track_id},
                )
        except Exception as e:
            logger.warning("set_pitch_status_failed", track_id=track_id, error=str(e))

    def _notify_accepted(self, track_id: str, spotify_uri: str, playlist_id: str | None = None) -> None:
        try:
            from ime.libs.shared.slack_notifier import SlackNotifier
            detail = f"Track: `{track_id}` | URI: {spotify_uri}"
            if playlist_id:
                detail += f" | Editorial playlist ID: {playlist_id}"
            notifier = SlackNotifier()
            notifier.notify(
                message=f"Spotify Editorial pitch *accepted* — track added to Editorial playlist. {detail}",
                level="info",
                track_id=track_id,
                title="Spotify Editorial pitch accepted",
            )
        except Exception as e:
            logger.warning("slack_notify_accepted_failed", track_id=track_id, error=str(e))
