"""
PROMPT-23: SpotifyForArtistsPitcher — отправка питча через Playwright.
Cookies сессии, форма питча (genre, moods, description, instruments), screenshot в MinIO, spotify_pitches = pending.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import structlog

from ..schemas import TrackMetadata, PitchContent

logger = structlog.get_logger(__name__)

SESSION_PATH = Path("tmp/spotify_for_artists_session.json")
BASE_URL = "https://artists.spotify.com"

try:
    from playwright.async_api import async_playwright
    from playwright.async_api import Browser, BrowserContext, Page
    HAS_PLAYWRIGHT = True
except ImportError:
    async_playwright = None  # type: ignore
    Browser = None  # type: ignore
    BrowserContext = None  # type: ignore
    Page = None  # type: ignore
    HAS_PLAYWRIGHT = False


def _minio_upload_screenshot(data: bytes, key: str) -> None:
    try:
        endpoint = os.environ.get("MINIO_ENDPOINT", "localhost:9000")
        access = os.environ.get("MINIO_ACCESS_KEY", "minioadmin")
        secret = os.environ.get("MINIO_SECRET_KEY", "minioadmin")
        bucket = os.environ.get("MINIO_BUCKET_SCREENSHOTS", "spotify-pitch-screenshots")
        use_ssl = os.environ.get("MINIO_USE_SSL", "0") == "1"
        from minio import Minio
        client = Minio(
            endpoint.replace("https://", "").replace("http://", "").split("/")[0],
            access_key=access, secret_key=secret, secure=use_ssl,
        )
        import io
        client.put_object(bucket, key, io.BytesIO(data), len(data), content_type="image/png")
        logger.info("screenshot_uploaded", key=key, bucket=bucket)
    except Exception as e:
        logger.warning("screenshot_upload_failed", key=key, error=str(e))


def _update_spotify_pitch_status(track_id: str, status: str) -> None:
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        engine = get_sync_engine()
        if engine is None:
            return
        with engine.begin() as conn:
            conn.execute(
                text("""
                INSERT INTO spotify_pitches (track_id, status, submitted_at, updated_at)
                VALUES (:track_id, :status, NOW(), NOW())
                ON CONFLICT (track_id) DO UPDATE SET status = :status, updated_at = NOW()
                """),
                {"track_id": track_id, "status": status},
            )
    except Exception as e:
        logger.warning("update_spotify_pitch_failed", track_id=track_id, error=str(e))


class SpotifyForArtistsPitcher:
    """Отправка Editorial Pitch в Spotify for Artists через Playwright."""

    def __init__(self, session_path: Path | str | None = None, headless: bool = True, screenshot_prefix: str = "spotify_pitch") -> None:
        self._session_path = Path(session_path or SESSION_PATH)
        self._headless = headless
        self._screenshot_prefix = screenshot_prefix

    def _load_cookies(self) -> list[dict[str, Any]]:
        if not self._session_path.is_file():
            return []
        try:
            with open(self._session_path, encoding="utf-8") as f:
                return json.load(f).get("cookies", [])
        except Exception:
            return []

    def _save_cookies(self, cookies: list[dict[str, Any]]) -> None:
        self._session_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._session_path, "w", encoding="utf-8") as f:
                json.dump({"cookies": cookies}, f, indent=0)
        except Exception as e:
            logger.warning("save_cookies_failed", error=str(e))

    async def _screenshot(self, page: Page, step: str, track_id: str) -> None:
        try:
            data = await page.screenshot(type="png")
            _minio_upload_screenshot(data, f"{self._screenshot_prefix}/{track_id}/{step}.png")
        except Exception as e:
            logger.warning("screenshot_failed", step=step, error=str(e))

    async def login(self) -> bool:
        """
        Проверяет сохранённую сессию (cookies). Если на странице логина — выполняет
        полный логин (SPOTIFY_ARTISTS_EMAIL / SPOTIFY_ARTISTS_PASSWORD из env), сохраняет cookies.
        """
        if not HAS_PLAYWRIGHT:
            return False
        email = os.environ.get("SPOTIFY_ARTISTS_EMAIL", "")
        password = os.environ.get("SPOTIFY_ARTISTS_PASSWORD", "")
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=self._headless)
            context = await browser.new_context()
            cookies = self._load_cookies()
            if cookies:
                await context.add_cookies(cookies)
            page = await context.new_page()
            await page.goto(f"{BASE_URL}/c/overview", wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_timeout(2000)
            url_lower = (await page.url()).lower()
            needs_login = "login" in url_lower or await page.query_selector('input[type="password"]')
            if needs_login:
                if not email or not password:
                    logger.warning("spotify_artists_credentials_missing")
                    await browser.close()
                    return False
                await page.fill('input[type="email"], input[name="email"], input[placeholder*="email"]', email)
                await page.fill('input[type="password"]', password)
                await page.click('button[type="submit"], input[type="submit"], [data-testid="login-button"]')
                await page.wait_for_load_state("networkidle", timeout=15000)
                new_cookies = await context.cookies()
                self._save_cookies(new_cookies)
                logger.info("spotify_artists_logged_in", saved_session=True)
            else:
                self._save_cookies(await context.cookies())
                logger.info("spotify_artists_session_reused")
            await browser.close()
        return True

    async def submit_pitch(self, track: TrackMetadata | dict[str, Any], pitch_content: PitchContent) -> bool:
        if not HAS_PLAYWRIGHT:
            return False
        track_id = track.get("track_id", track.get("id", "unknown")) if isinstance(track, dict) else (track.track_id or "unknown")
        logged_in = await self.login()
        if not logged_in:
            return False
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=self._headless)
            context = await browser.new_context()
            await context.add_cookies(self._load_cookies())
            page = await context.new_page()
            try:
                await page.goto(f"{BASE_URL}/c/song/{track_id}/pitch", wait_until="domcontentloaded", timeout=20000)
                await self._screenshot(page, "01_pitch_form", track_id)
                await page.fill('textarea[name="pitch"], textarea[placeholder*="pitch"], [data-testid="pitch-description"]', pitch_content.description)
                genre_sel = await page.query_selector('select[name="primary_genre"], [data-testid="primary-genre"]')
                if genre_sel:
                    await genre_sel.select_option(label=pitch_content.primary_genre)
                for i, mood in enumerate(pitch_content.mood_tags[:3]):
                    mood_el = await page.query_selector(f'[data-testid="mood-{i}"], input[name="mood_{i}"]')
                    if mood_el:
                        await mood_el.fill(mood)
                instruments_el = await page.query_selector('input[name="instruments"], [data-testid="instruments"]')
                if instruments_el:
                    await instruments_el.fill(", ".join(pitch_content.instruments))
                if pitch_content.cultural_moment:
                    await page.fill('input[name="cultural_moment"], [data-testid="cultural-moment"]', pitch_content.cultural_moment)
                await self._screenshot(page, "02_filled", track_id)
                await page.click('button[type="submit"]:has-text("Submit"), button:has-text("Pitch"), [data-testid="submit-pitch"]')
                await page.wait_for_load_state("networkidle", timeout=15000)
                await self._screenshot(page, "03_confirm", track_id)
                _update_spotify_pitch_status(track_id, "pending")
                logger.info("spotify_pitch_submitted", track_id=track_id)
                return True
            finally:
                await browser.close()
        return False
