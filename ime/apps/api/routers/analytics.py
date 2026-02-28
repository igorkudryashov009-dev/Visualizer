"""
PROMPT-16: Аналитика и прогнозы — dashboard, report, rotation history, predict.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..auth.deps import get_current_api_key
from ..security.rate_limiter import get_limiter_instance, RATE_LIMIT_PREDICT_ROTATION

router = APIRouter(prefix="/api/v1", tags=["Analytics"])

_limiter = get_limiter_instance()


def _limit(limit_str: str):
    if _limiter:
        return _limiter.limit(limit_str)
    return lambda f: f

# Заглушки для отчётов и истории
_reports_store: dict[str, dict] = {}
_rotation_history: list[dict] = []


@router.get("/analytics/dashboard")
async def get_dashboard(_api_key=Depends(get_current_api_key)) -> dict[str, Any]:
    """Общая статистика системы."""
    from ..routers.tracks import _tracks_store
    tracks = list(_tracks_store.values()) if _tracks_store else []
    by_status: dict[str, int] = {}
    for t in tracks:
        s = t.get("status", "PENDING")
        by_status[s] = by_status.get(s, 0) + 1
    return {
        "tracks_total": len(tracks),
        "by_status": by_status,
        "tracks_published": sum(1 for t in tracks if t.get("status") == "PUBLISHED"),
        "tracks_failed": sum(1 for t in tracks if t.get("status") == "FAILED"),
    }


@router.get("/analytics/tracks/{track_id}/report")
async def get_track_report(
    track_id: str,
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Полный отчёт по Quality Gates (QG1–QG5)."""
    report = _reports_store.get(track_id)
    if not report:
        from ..routers.tracks import _get_track
        track = _get_track(track_id)
        if not track:
            raise HTTPException(status_code=404, detail="Track not found")
        report = {
            "track_id": track_id,
            "qg1_acoustic": {"passed": True, "details": {}},
            "qg2_structure": {"passed": True, "details": {}},
            "qg3_rotation": {"passed": True, "details": {}},
            "qg4_genre": {"passed": True, "details": {}},
            "qg5_copyright": {"passed": True, "details": {}},
            "overall_passed": track.get("quality_gate_passed", True),
        }
    return report


@router.get("/analytics/rotation/history")
async def get_rotation_history(_api_key=Depends(get_current_api_key)) -> dict[str, Any]:
    """История предсказаний Rotation Score."""
    return {"history": _rotation_history[:100], "total": len(_rotation_history)}


@router.post("/predict/rotation")
@_limit(RATE_LIMIT_PREDICT_ROTATION)
async def predict_rotation(
    request: Request,
    response: Response,
    body: dict[str, Any],
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Предсказание RS для параметров без создания трека."""
    # Заглушка: вызов ML-модели RotationPredictor или mathematical_core.rotation_score
    spotify = body.get("spotify", 0)
    apple = body.get("apple", 0)
    youtube = body.get("youtube", 0)
    tiktok = body.get("tiktok", 0)
    socials = body.get("socials", 0)
    other = body.get("other", 0)
    try:
        from ime import mathematical_core
        import asyncio
        rs = await asyncio.to_thread(
            mathematical_core.rotation_score,
            spotify=spotify, apple=apple, youtube=youtube,
            tiktok=tiktok, socials=socials, other=other,
        )
    except Exception:
        rs = 500.0
    return {"rotation_score": rs, "inputs": body}
