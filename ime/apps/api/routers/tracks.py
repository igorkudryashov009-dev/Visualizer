"""
PROMPT-16: Эндпоинты треков — generate, get, status, download, list, delete, qg/run.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from ..auth.deps import get_current_api_key, require_role
from ..auth.schemas import APIKeyRole
from ..security.rate_limiter import get_limiter_instance, RATE_LIMIT_TRACKS_GENERATE, RATE_LIMIT_TRACKS_GET

router = APIRouter(prefix="/api/v1/tracks", tags=["Tracks"])

_limiter = get_limiter_instance()


def _limit(limit_str: str):
    """Декоратор лимита или no-op, если SlowAPI не подключён."""
    if _limiter:
        return _limiter.limit(limit_str)
    return lambda f: f


# Заглушка хранилища треков (в проде — PostgreSQL)
_tracks_store: dict[str, dict[str, Any]] = {}


def _get_track(track_id: str) -> dict | None:
    return _tracks_store.get(track_id)


@router.post("/generate")
@_limit(RATE_LIMIT_TRACKS_GENERATE)
async def generate_track(
    request: Request,
    response: Response,
    body: dict[str, Any],
    _api_key=Depends(require_role(APIKeyRole.write.value, APIKeyRole.admin.value)),
) -> dict[str, Any]:
    """Запуск процесса генерации трека."""
    track_id = body.get("track_id") or body.get("track_id", "")
    genre_key = body.get("genre_key", "rock_top10")
    if not track_id:
        raise HTTPException(status_code=422, detail="track_id required")
    _tracks_store[track_id] = {
        "id": track_id,
        "status": "GENERATING",
        "genre_key": genre_key,
        "steps": [],
        "created_at": None,
    }
    # Здесь вызов CompositionPipeline.generate_track (async) в фоне
    return {"track_id": track_id, "status": "GENERATING", "message": "Generation started"}


@router.get("/{track_id}")
@_limit(RATE_LIMIT_TRACKS_GET)
async def get_track(
    request: Request,
    response: Response,
    track_id: str,
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Получение метаданных трека."""
    track = _get_track(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    return {
        "id": track["id"],
        "status": track.get("status", "PENDING"),
        "genre_key": track.get("genre_key"),
        "audio_uri": track.get("audio_uri"),
        "master_uri": track.get("master_uri"),
        "quality_gate_level": track.get("quality_gate_level"),
        "quality_gate_passed": track.get("quality_gate_passed"),
    }


@router.get("/{track_id}/status")
@_limit(RATE_LIMIT_TRACKS_GET)
async def get_track_status(
    request: Request,
    response: Response,
    track_id: str,
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Статус выполнения (шаги 1–12)."""
    track = _get_track(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    return {
        "track_id": track_id,
        "status": track.get("status", "PENDING"),
        "steps": track.get("steps", []),
        "current_step": len(track.get("steps", [])),
    }


@router.get("/{track_id}/download/{format}")
@_limit(RATE_LIMIT_TRACKS_GET)
async def get_download(
    request: Request,
    response: Response,
    track_id: str,
    format: str,
    _api_key=Depends(get_current_api_key),
) -> dict[str, str]:
    """Ссылка на скачивание (wav, mp3, flac)."""
    if format not in ("wav", "mp3", "flac"):
        raise HTTPException(status_code=422, detail="format must be wav, mp3, or flac")
    track = _get_track(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    uri = track.get("master_uri") or track.get("audio_uri") or ""
    return {"track_id": track_id, "format": format, "download_url": uri or f"/api/v1/tracks/{track_id}/file/{format}"}


@router.get("")
@_limit(RATE_LIMIT_TRACKS_GET)
async def list_tracks(
    request: Request,
    response: Response,
    genre: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    date_from: Optional[str] = Query(None),
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Список треков с фильтрами по жанру, статусу и дате."""
    items = list(_tracks_store.values())
    if genre:
        items = [t for t in items if t.get("genre_key") == genre]
    if status_filter:
        items = [t for t in items if t.get("status") == status_filter]
    return {"tracks": items, "total": len(items)}


@router.delete("/{track_id}")
async def delete_track(
    track_id: str,
    _api_key=Depends(require_role(APIKeyRole.write.value, APIKeyRole.admin.value)),
) -> dict[str, str]:
    """Удаление трека из БД и Storage."""
    if track_id not in _tracks_store:
        raise HTTPException(status_code=404, detail="Track not found")
    del _tracks_store[track_id]
    return {"status": "deleted", "track_id": track_id}


@router.post("/{track_id}/qg/run")
async def run_quality_gates(
    track_id: str,
    _api_key=Depends(require_role(APIKeyRole.write.value, APIKeyRole.admin.value)),
) -> dict[str, Any]:
    """Принудительный перезапуск Quality Gates."""
    track = _get_track(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    track["status"] = "QUALITY_GATE"
    track["steps"] = track.get("steps", []) + [{"step": 7, "name": "quality_gates", "status": "started"}]
    return {"track_id": track_id, "status": "QUALITY_GATE", "message": "Quality gates run triggered"}
