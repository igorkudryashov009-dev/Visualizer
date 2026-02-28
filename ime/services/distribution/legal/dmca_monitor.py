"""
PROMPT-29: DMCAMonitor — еженедельная проверка published треков на copyright claims (AudD, Spotify Content ID).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

DISPUTE_FORM_URL = os.environ.get("IME_DMCA_DISPUTE_FORM_URL", "https://example.com/dmca-dispute")
SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")


def _get_engine():
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        return get_sync_engine()
    except Exception:
        return None


def _send_slack(text: str) -> None:
    if not SLACK_WEBHOOK_URL:
        return
    try:
        import json
        import urllib.request
        req = urllib.request.Request(
            SLACK_WEBHOOK_URL,
            data=json.dumps({"text": text}).encode(),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=5)
    except Exception as e:
        logger.warning("slack_dmca_failed", error=str(e))


def _record_claim(track_id: str, claim_type: str, claimant: str, status: str = "detected") -> None:
    engine = _get_engine()
    if not engine:
        return
    try:
        from sqlalchemy import text
        with engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO dmca_claims (track_id, claim_type, claimant, detected_at, status)
                    VALUES (:track_id, :claim_type, :claimant, :detected_at, :status)
                """),
                {
                    "track_id": track_id,
                    "claim_type": claim_type,
                    "claimant": claimant,
                    "detected_at": datetime.now(timezone.utc),
                    "status": status,
                },
            )
    except Exception as e:
        logger.warning("dmca_claim_insert_failed", track_id=track_id, error=str(e))


class DMCAMonitor:
    """
    Еженедельная проверка всех published треков: AudD API на copyright claims,
    Spotify API на content ID matches. При обнаружении — Slack и запись в dmca_claims.
    """

    def __init__(self):
        self._engine = _get_engine()
        self.audd_api_key = os.environ.get("AUDD_API_KEY")
        self.spotify_client_id = os.environ.get("SPOTIFY_CLIENT_ID")
        self.spotify_client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET")

    def check_all_published_tracks(self) -> dict[str, Any]:
        """
        Для каждого published трека проверяет AudD и Spotify на claims.
        Возвращает статистику: checked, claims_found, notifications_sent.
        """
        if not self._engine:
            logger.warning("dmca_monitor_no_db")
            return {"checked": 0, "claims_found": 0, "notifications_sent": 0}

        try:
            from sqlalchemy import text
            with self._engine.connect() as conn:
                rows = conn.execute(
                    text("SELECT id, title, isrc FROM tracks WHERE status = 'PUBLISHED'"),
                ).fetchall()
        except Exception as e:
            logger.warning("dmca_fetch_tracks_failed", error=str(e))
            return {"checked": 0, "claims_found": 0, "notifications_sent": 0}

        checked = 0
        claims_found = 0
        notifications_sent = 0

        for row in (rows or []):
            track_id, title, isrc = row[0], row[1], row[2]
            checked += 1
            claim = self._check_audd(track_id, title, isrc)
            if claim:
                claims_found += 1
                _record_claim(track_id, claim.get("claim_type", "audd"), claim.get("claimant", "unknown"))
                _send_slack(
                    f"DMCA/Copyright claim detected | track_id={track_id} | type={claim.get('claim_type')} | "
                    f"claimant={claim.get('claimant')} | Dispute form: {DISPUTE_FORM_URL}"
                )
                notifications_sent += 1
            claim2 = self._check_spotify_content_id(track_id, title)
            if claim2:
                claims_found += 1
                _record_claim(track_id, "spotify_content_id", claim2.get("claimant", "Spotify"))
                _send_slack(
                    f"Spotify Content ID match | track_id={track_id} | {claim2.get('details', '')} | "
                    f"Dispute form: {DISPUTE_FORM_URL}"
                )
                notifications_sent += 1

        logger.info("dmca_check_done", checked=checked, claims_found=claims_found)
        return {"checked": checked, "claims_found": claims_found, "notifications_sent": notifications_sent}

    def _check_audd(self, track_id: str, title: str, isrc: str | None) -> dict[str, Any] | None:
        """Проверка через AudD API на новые copyright claims."""
        if not self.audd_api_key:
            return None
        try:
            import httpx
            r = httpx.get(
                "https://api.audd.io/",
                params={
                    "api_key": self.audd_api_key,
                    "isrc": isrc or "",
                    "title": title or "",
                },
                timeout=10,
            )
            if r.status_code != 200:
                return None
            data = r.json()
            if data.get("result") and data.get("result", {}).get("copyright_claim"):
                return {
                    "claim_type": "audd_copyright",
                    "claimant": data.get("result", {}).get("claimant", "unknown"),
                }
        except Exception as e:
            logger.debug("audd_check_failed", track_id=track_id, error=str(e))
        return None

    def _check_spotify_content_id(self, track_id: str, title: str) -> dict[str, Any] | None:
        """Проверка через Spotify API на content ID matches (если есть доступ к Content ID dashboard)."""
        if not self.spotify_client_id or not self.spotify_client_secret:
            return None
        try:
            import httpx
            token_r = httpx.post(
                "https://accounts.spotify.com/api/token",
                data={"grant_type": "client_credentials"},
                auth=(self.spotify_client_id, self.spotify_client_secret),
                timeout=10,
            )
            if token_r.status_code != 200:
                return None
            token = token_r.json().get("access_token")
            if not token:
                return None
            # Spotify Content ID API (если доступен) или проверка через catalog
            r = httpx.get(
                "https://api.spotify.com/v1/me/content-id/matches",
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
            if r.status_code == 200:
                data = r.json()
                items = data.get("matches", data.get("items", []))
                for m in items:
                    if m.get("track_id") == track_id or title and (title in str(m.get("title", ""))):
                        return {"claimant": "Spotify", "details": str(m)}
        except Exception as e:
            logger.debug("spotify_content_id_check_failed", track_id=track_id, error=str(e))
        return None
