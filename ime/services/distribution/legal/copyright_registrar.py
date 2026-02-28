"""
PROMPT-29: CopyrightRegistrar — пакет регистрации и AI disclosure текст для треков.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

BUCKET_LEGAL = os.environ.get("MINIO_BUCKET_LEGAL", "ime-legal")
PREFIX_LEGAL = "legal"


def _minio_client():
    from minio import Minio
    endpoint = os.environ.get("MINIO_ENDPOINT", "localhost:9000").replace("https://", "").replace("http://", "").split("/")[0]
    return Minio(
        endpoint,
        access_key=os.environ.get("MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=os.environ.get("MINIO_SECRET_KEY", "minioadmin"),
        secure=os.environ.get("MINIO_USE_SSL", "0") == "1",
    )


def _ensure_bucket(client, bucket: str) -> None:
    try:
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
    except Exception as e:
        logger.warning("minio_bucket_check", bucket=bucket, error=str(e))


class CopyrightRegistrar:
    """
    Создание пакета регистрации авторских прав и генерация AI disclosure текста.
    """

    def __init__(self, bucket: str = BUCKET_LEGAL):
        self.bucket = bucket

    def create_registration_package(self, track: dict[str, Any]) -> str:
        """
        Создаёт JSON документ регистрации и сохраняет в MinIO ime-legal как
        legal/{track_id}/registration.json.
        Возвращает object key (legal/{track_id}/registration.json).
        """
        track_id = str(track.get("id", track.get("track_id", "")))
        if not track_id:
            raise ValueError("track must have id or track_id")

        creation_date = track.get("creation_date") or track.get("created_at") or datetime.now(timezone.utc).isoformat()
        if hasattr(creation_date, "isoformat"):
            creation_date = creation_date.isoformat()

        doc = {
            "track_id": track_id,
            "title": track.get("title", ""),
            "creation_date": creation_date,
            "ai_models_used": track.get("ai_models_used", ["ACE", "DSP", "IME"]) if isinstance(track.get("ai_models_used"), list) else ["ACE", "DSP", "IME"],
            "human_contributions": track.get("human_contributions", "Selection of genre and thematic direction, quality assessment, and final approval of the composition."),
            "composition_parameters": {
                "bpm": track.get("bpm"),
                "key": track.get("musical_key", track.get("key")),
                "structure": track.get("structure", "intro-verse-chorus-verse-chorus-outro"),
            },
            "generation_timestamp": datetime.now(timezone.utc).isoformat(),
            "project_version": os.environ.get("IME_PROJECT_VERSION", "1.0"),
        }

        key = f"{PREFIX_LEGAL}/{track_id}/registration.json"
        data = json.dumps(doc, indent=2).encode("utf-8")
        try:
            client = _minio_client()
            _ensure_bucket(client, self.bucket)
            import io
            client.put_object(self.bucket, key, io.BytesIO(data), len(data), content_type="application/json")
            logger.info("registration_package_created", track_id=track_id, key=key)
        except Exception as e:
            logger.warning("registration_package_upload_failed", track_id=track_id, error=str(e))
            raise
        return key

    def generate_ai_disclosure_text(self, track: dict[str, Any]) -> str:
        """
        Генерирует юридически корректный AI disclosure текст на английском через Claude API.
        Возвращает текст для ID3 тегов и платформенных метаданных.
        """
        ai_models = track.get("ai_models_used", ["ACE", "DSP", "IME"])
        ai_models_str = ", ".join(ai_models) if isinstance(ai_models, list) else str(ai_models)
        artist_name = track.get("artist", track.get("artist_name", "the artist"))
        year = datetime.now(timezone.utc).year
        human = track.get("human_contributions", "selection of genre, thematic direction, quality assessment, and final approval.")

        api_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_API_KEY")
        if api_key:
            try:
                return self._call_claude_for_disclosure(
                    ai_models_str=ai_models_str,
                    artist_name=artist_name,
                    year=year,
                    human_contributions=human,
                    api_key=api_key,
                )
            except Exception as e:
                logger.warning("claude_disclosure_failed", error=str(e))

        return (
            f"This musical work was created with AI assistance. Primary generation was "
            f"performed by {ai_models_str}. Human creative contributions include: {human} "
            f"The work was created by {artist_name} using the Infinite Music Engine platform in {year}."
        )

    def _call_claude_for_disclosure(
        self,
        ai_models_str: str,
        artist_name: str,
        year: int,
        human_contributions: str,
        api_key: str,
    ) -> str:
        import httpx
        url = os.environ.get("ANTHROPIC_API_URL", "https://api.anthropic.com/v1/messages")
        body = {
            "model": os.environ.get("CLAUDE_DISCLOSURE_MODEL", "claude-3-5-sonnet-20241022"),
            "max_tokens": 256,
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "Generate a single paragraph of legal AI disclosure text in English for a musical work. "
                        f"Use these facts: AI models used: {ai_models_str}. Artist: {artist_name}. Year: {year}. "
                        f"Human contributions: {human_contributions}. "
                        "Output only the paragraph, no quotes or preamble. "
                        "Start with: This musical work was created with AI assistance."
                    ),
                },
            ],
        }
        r = httpx.post(
            url,
            json=body,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            timeout=30,
        )
        r.raise_for_status()
        data = r.json()
        for block in data.get("content", []):
            if block.get("type") == "text":
                return block.get("text", "").strip()
        return ""
