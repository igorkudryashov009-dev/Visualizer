"""
PROMPT-24: TikTokAPIClient — TikTok for Developers API. upload_video, create_waveform_video (ffmpeg 1080×1920).
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

TIKTOK_VIDEO_WIDTH = 1080
TIKTOK_VIDEO_HEIGHT = 1920

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    httpx = None  # type: ignore
    HAS_HTTPX = False


class TikTokAPIClient:
    """Загрузка видео через TikTok for Developers API."""

    def __init__(self, access_token: str | None = None, open_id: str | None = None) -> None:
        self._token = access_token or os.environ.get("TIKTOK_ACCESS_TOKEN", "")
        self._open_id = open_id or os.environ.get("TIKTOK_OPEN_ID", "")

    def upload_video(self, video_path: str, caption: str, sound_id: str | None = None) -> dict[str, Any] | None:
        """
        Загружает видео через TikTok Content Posting API.
        Возвращает { publish_id, status } или None при ошибке.
        """
        if not HAS_HTTPX or not self._token or not os.path.isfile(video_path):
            logger.warning("tiktok_upload_skipped", reason="no token or file")
            return None
        try:
            with open(video_path, "rb") as f:
                video_data = f.read()
            files = {"video": (Path(video_path).name, video_data, "video/mp4")}
            data: dict[str, Any] = {"caption": (caption or "")[:2200]}
            if sound_id:
                data["sound_id"] = sound_id
            r = httpx.post(
                "https://open.tiktokapis.com/v2/post/publish/video/init/",
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Content-Type": "multipart/form-data",
                },
                data=data,
                files=files,
                timeout=120,
            )
            if r.status_code == 200:
                return r.json()
            logger.warning("tiktok_upload_failed", status=r.status_code, body=r.text)
            return None
        except Exception as e:
            logger.warning("tiktok_upload_error", error=str(e))
            return None

    def create_waveform_video(self, audio_path: str, output_path: str, background_image_path: str | None = None) -> str:
        """
        Через ffmpeg создаёт видео 1080×1920 с анимированной визуализацией звуковой волны
        поверх background image (artwork трека). Вертикальное для TikTok.
        """
        return create_waveform_video(audio_path, output_path, background_image_path)


def create_waveform_video(audio_path: str, output_path: str, background_image_path: str | None = None) -> str:
    """
    Через ffmpeg создаёт видео 1080×1920 с анимированной визуализацией звуковой волны
    поверх background image (artwork трека). Вертикальное для TikTok.
    """
    if not os.path.isfile(audio_path):
        raise FileNotFoundError(audio_path)
    bg = background_image_path or ""
    if not bg or not os.path.isfile(bg):
        bg = ""
    out_dir = Path(output_path).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    # Анимированная волна: showwaves (video) поверх background image 1080x1920
    if bg:
        filt = (
            f"[1:v]scale={TIKTOK_VIDEO_WIDTH}:{TIKTOK_VIDEO_HEIGHT}[bg];"
            f"[0:a]showwaves=s={TIKTOK_VIDEO_WIDTH}x400:mode=line:colors=0xffffff[wave];"
            "[bg][wave]overlay=0:(main_h-overlay_h)/2[out]"
        )
        cmd = [
            "ffmpeg", "-y", "-i", audio_path, "-i", bg,
            "-filter_complex", filt, "-map", "[out]", "-map", "0:a",
            "-c:v", "libx264", "-c:a", "aac", "-shortest", output_path,
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-i", audio_path,
            "-f", "lavfi", "-i", f"color=c=black:s={TIKTOK_VIDEO_WIDTH}x{TIKTOK_VIDEO_HEIGHT}:r=30:d=600",
            "-filter_complex",
            f"[0:a]showwaves=s={TIKTOK_VIDEO_WIDTH}x400:mode=line:colors=white[wave];[1:v][wave]overlay=0:(main_h-overlay_h)/2[out]",
            "-map", "[out]", "-map", "0:a", "-c:v", "libx264", "-c:a", "aac", "-shortest", output_path,
        ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=300)
        return output_path
    except subprocess.CalledProcessError as e:
        logger.warning("waveform_video_failed", stderr=e.stderr.decode() if e.stderr else "")
        raise
    except FileNotFoundError:
        logger.warning("ffmpeg_not_found")
        raise RuntimeError("ffmpeg not found")
