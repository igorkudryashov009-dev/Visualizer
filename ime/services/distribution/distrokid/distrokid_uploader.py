"""
PROMPT-22: DistroKidUploader — browser automation через Playwright async API.
Cookies в tmp/distrokid_session.json, логин из env, скриншоты в MinIO, retry 3 при загрузке файла.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import structlog

from ..schemas import TrackMetadata, ReleaseMetadata

logger = structlog.get_logger(__name__)

SESSION_PATH = Path("tmp/distrokid_session.json")
BASE_URL = "https://distrokid.com"
UPLOAD_RETRIES = 3

try:
    from playwright.async_api import async_playwright, Browser, BrowserContext, Page
    HAS_PLAYWRIGHT = True
except ImportError:
    async_playwright = None  # type: ignore
    Browser = None  # type: ignore
    BrowserContext = None  # type: ignore
    Page = None  # type: ignore
    HAS_PLAYWRIGHT = False


def _minio_upload_screenshot(data: bytes, key: str) -> None:
    """Загружает скриншот в MinIO для аудита."""
    try:
        endpoint = os.environ.get("MINIO_ENDPOINT", "localhost:9000")
        access = os.environ.get("MINIO_ACCESS_KEY", "minioadmin")
        secret = os.environ.get("MINIO_SECRET_KEY", "minioadmin")
        bucket = os.environ.get("MINIO_BUCKET_SCREENSHOTS", "distrokid-screenshots")
        use_ssl = os.environ.get("MINIO_USE_SSL", "0") == "1"
        from urllib.parse import urlparse
        from minio import Minio
        host = endpoint.replace("https://", "").replace("http://", "").split("/")[0]
        client = Minio(host, access_key=access, secret_key=secret, secure=use_ssl)
        import io
        client.put_object(bucket, key, io.BytesIO(data), len(data), content_type="image/png")
        logger.info("screenshot_uploaded", key=key, bucket=bucket)
    except Exception as e:
        logger.warning("screenshot_upload_failed", key=key, error=str(e))


class DistroKidUploader:
    """
    Загрузка треков в DistroKid через Playwright (нет публичного API).
    Сессия в tmp/distrokid_session.json, скриншоты на каждом шаге в MinIO.
    """

    def __init__(
        self,
        session_path: Path | str | None = None,
        headless: bool = True,
        screenshot_prefix: str = "distrokid",
    ) -> None:
        self._session_path = Path(session_path or SESSION_PATH)
        self._headless = headless
        self._screenshot_prefix = screenshot_prefix
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    async def _screenshot(self, step: str, track_id: str) -> None:
        """Скриншот страницы и загрузка в MinIO."""
        if not self._page:
            return
        try:
            data = await self._page.screenshot(type="png")
            key = f"{self._screenshot_prefix}/{track_id}/{step}.png"
            _minio_upload_screenshot(data, key)
        except Exception as e:
            logger.warning("screenshot_failed", step=step, error=str(e))

    async def _ensure_session_dir(self) -> None:
        self._session_path.parent.mkdir(parents=True, exist_ok=True)

    def _load_cookies(self) -> list[dict[str, Any]]:
        if not self._session_path.is_file():
            return []
        try:
            with open(self._session_path, encoding="utf-8") as f:
                data = json.load(f)
            return data.get("cookies", [])
        except Exception:
            return []

    def _save_cookies(self, cookies: list[dict[str, Any]]) -> None:
        self._ensure_session_dir()
        try:
            with open(self._session_path, "w", encoding="utf-8") as f:
                json.dump({"cookies": cookies}, f, indent=0)
        except Exception as e:
            logger.warning("save_cookies_failed", error=str(e))

    async def login(self) -> bool:
        """
        Проверяет сохранённую сессию; если есть — пробует использовать (goto home).
        Если нет или устарела (редирект на логин) — полный логин (email/password из env), сохраняет cookies.
        """
        if not HAS_PLAYWRIGHT:
            logger.warning("playwright_not_installed")
            return False
        email = os.environ.get("DISTROKID_EMAIL", "")
        password = os.environ.get("DISTROKID_PASSWORD", "")
        if not email or not password:
            logger.warning("distrokid_credentials_missing")
            return False

        await self._ensure_session_dir()
        async with async_playwright() as p:
            self._browser = await p.chromium.launch(headless=self._headless)
            self._context = await self._browser.new_context()
            cookies = self._load_cookies()
            if cookies:
                await self._context.add_cookies(cookies)
            self._page = await self._context.new_page()
            await self._page.goto(f"{BASE_URL}/home", wait_until="domcontentloaded", timeout=20000)
            await self._page.wait_for_timeout(2000)
            url_lower = (await self._page.url()).lower()
            needs_login = "login" in url_lower or await self._page.query_selector('input[type="password"]')
            if needs_login:
                await self._page.fill('input[type="email"], input[name="email"]', email)
                await self._page.fill('input[type="password"]', password)
                await self._page.click('button[type="submit"], input[type="submit"], [data-testid="login"]')
                await self._page.wait_for_load_state("networkidle", timeout=15000)
                new_cookies = await self._context.cookies()
                self._save_cookies(new_cookies)
                logger.info("distrokid_logged_in", saved_session=True)
            else:
                logger.info("distrokid_session_reused")
            await self._browser.close()
        return True

    async def upload_track(self, track: TrackMetadata, metadata: ReleaseMetadata) -> str | None:
        """
        Навигация на страницу загрузки, заполнение полей, загрузка MP3 и artwork,
        AI disclosure, подтверждение. Возвращает ISRC из подтверждения DistroKid.
        Retry 3 при ошибке загрузки файла. Скриншоты на каждом шаге в MinIO.
        """
        if not HAS_PLAYWRIGHT:
            logger.warning("playwright_not_installed")
            return None
        track_id = track.track_id or "unknown"
        logged_in = await self.login()
        if not logged_in:
            return None

        async with async_playwright() as p:
            self._browser = await p.chromium.launch(headless=self._headless)
            self._context = await self._browser.new_context()
            await self._context.add_cookies(self._load_cookies())
            self._page = await self._context.new_page()

            try:
                await self._page.goto(f"{BASE_URL}/upload", wait_until="domcontentloaded", timeout=20000)
                await self._screenshot("01_upload_page", track_id)

                # Название
                await self._page.fill('input[name="title"], input[placeholder*="Title"], [data-testid="title"]', metadata.title)
                # Исполнитель + featuring
                await self._page.fill('input[name="artist"], input[placeholder*="Artist"]', metadata.artist)
                if metadata.featuring:
                    await self._page.fill('input[name="featuring"], input[placeholder*="Featuring"]', metadata.featuring)
                # Жанр
                genre_sel = await self._page.query_selector('select[name="genre"], select[data-testid="genre"]')
                if genre_sel:
                    await genre_sel.select_option(label=metadata.genre)
                # Дата релиза
                await self._page.fill('input[name="release_date"], input[type="date"]', metadata.release_date.isoformat())
                # Explicit: No
                if await self._page.query_selector('input[name="explicit"], [data-testid="explicit"]'):
                    await self._page.uncheck('input[name="explicit"]')
                await self._screenshot("02_metadata_filled", track_id)

                # Загрузка MP3 (320kbps) с retry
                for attempt in range(UPLOAD_RETRIES):
                    try:
                        file_input = await self._page.query_selector('input[type="file"][accept*="audio"], input[name="audio"]')
                        if file_input and metadata.mp3_path and os.path.isfile(metadata.mp3_path):
                            await file_input.set_input_files(metadata.mp3_path)
                            break
                    except Exception as e:
                        if attempt == UPLOAD_RETRIES - 1:
                            raise
                        logger.warning("mp3_upload_retry", attempt=attempt + 1, error=str(e))
                        await self._page.wait_for_timeout(2000)
                await self._screenshot("03_mp3_uploaded", track_id)

                # Artwork 3000x3000
                art_input = await self._page.query_selector('input[type="file"][accept*="image"], input[name="artwork"]')
                if art_input and metadata.artwork_path and os.path.isfile(metadata.artwork_path):
                    await art_input.set_input_files(metadata.artwork_path)
                await self._screenshot("04_artwork_uploaded", track_id)

                # Тексты песен
                if metadata.lyrics:
                    await self._page.fill('textarea[name="lyrics"], textarea[placeholder*="Lyrics"]', metadata.lyrics)
                # AI disclosure чекбокс и описание
                await self._page.check('input[name="ai_disclosure"], input[data-ai-disclosure], [data-testid="ai-disclosure"]')
                await self._page.fill('textarea[name="ai_description"], textarea[placeholder*="AI"]', metadata.ai_disclosure)
                await self._screenshot("05_ai_disclosure", track_id)

                # Подтверждение загрузки
                await self._page.click('button[type="submit"]:has-text("Submit"), button:has-text("Upload"), [data-testid="submit"]')
                await self._page.wait_for_load_state("networkidle", timeout=60000)
                await self._screenshot("06_confirm", track_id)

                # Извлечение ISRC из подтверждения DistroKid
                isrc_el = await self._page.query_selector('[data-isrc], .isrc, [class*="isrc"]')
                isrc = None
                if isrc_el:
                    isrc = await isrc_el.text_content()
                    if isrc:
                        isrc = isrc.strip().split()[-1] if " " in isrc else isrc.strip()
                if not isrc:
                    isrc = metadata.isrc
                return isrc
            finally:
                await self._browser.close()
        return None
