"""
PROMPT-30: REST API для A/B экспериментов — список, создание, детали, результаты, применение победителя, история.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ..auth.deps import get_current_api_key

router = APIRouter(prefix="/api/v1/experiments", tags=["Experiments"])


def _get_manager():
    from ime.services.rie.ab_testing.experiment_manager import ABExperimentManager
    return ABExperimentManager()


def _experiment_to_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    import json
    va = row[3]
    vb = row[4]
    if hasattr(va, "keys"):
        pass
    elif isinstance(va, str):
        try:
            va = json.loads(va)
        except Exception:
            va = {}
    else:
        va = {}
    if hasattr(vb, "keys"):
        pass
    elif isinstance(vb, str):
        try:
            vb = json.loads(vb)
        except Exception:
            vb = {}
    else:
        vb = {}
    return {
        "id": row[0],
        "name": row[1],
        "variable": row[2],
        "variant_a_params": va,
        "variant_b_params": vb,
        "genre": row[5],
        "sample_size": row[6],
        "status": row[7],
        "winner": row[8],
        "p_value": float(row[9]) if row[9] is not None else None,
        "effect_size": float(row[10]) if row[10] is not None else None,
        "result_applied": bool(row[11]),
        "created_at": row[12].isoformat() if hasattr(row[12], "isoformat") else str(row[12]),
        "evaluated_at": row[13].isoformat() if row[13] and hasattr(row[13], "isoformat") else str(row[13]) if row[13] else None,
        "applied_at": row[14].isoformat() if row[14] and hasattr(row[14], "isoformat") else str(row[14]) if row[14] else None,
    }


@router.get("", response_model=dict)
async def list_experiments(_api_key=Depends(get_current_api_key)) -> dict[str, Any]:
    """Список всех экспериментов с статусом."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        engine = get_sync_engine()
        if not engine:
            return {"experiments": []}
        with engine.connect() as conn:
            rows = conn.execute(
                text("""
                    SELECT id, name, variable, variant_a_params, variant_b_params, genre, sample_size,
                           status, winner, p_value, effect_size, result_applied, created_at, evaluated_at, applied_at
                    FROM ab_experiments ORDER BY created_at DESC
                """)
            ).fetchall()
        return {"experiments": [_experiment_to_dict(r) for r in (rows or [])]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("", response_model=dict)
async def create_experiment(
    body: dict[str, Any],
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Создать новый A/B эксперимент."""
    name = body.get("name") or body.get("variable", "experiment")
    variable = body.get("variable", "param")
    variant_a_params = body.get("variant_a_params", {})
    variant_b_params = body.get("variant_b_params", {})
    genre = body.get("genre", "rock")
    sample_size = int(body.get("sample_size", 5))
    try:
        return _get_manager().create_experiment(
            name=name,
            variable=variable,
            variant_a_params=variant_a_params,
            variant_b_params=variant_b_params,
            genre=genre,
            sample_size=sample_size,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/history", response_model=dict)
async def experiments_history(_api_key=Depends(get_current_api_key)) -> dict[str, Any]:
    """История всех применённых оптимизаций."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        engine = get_sync_engine()
        if not engine:
            return {"history": []}
        with engine.connect() as conn:
            rows = conn.execute(
                text("""
                    SELECT id, name, variable, winner, genre, effect_size, p_value, applied_at
                    FROM ab_experiments WHERE result_applied = TRUE ORDER BY applied_at DESC
                """)
            ).fetchall()
        history = []
        for r in (rows or []):
            history.append({
                "experiment_id": r[0],
                "name": r[1],
                "variable": r[2],
                "winner": r[3],
                "genre": r[4],
                "effect_size": float(r[5]) if r[5] is not None else None,
                "p_value": float(r[6]) if r[6] is not None else None,
                "applied_at": r[7].isoformat() if r[7] and hasattr(r[7], "isoformat") else str(r[7]),
            })
        return {"history": history}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{exp_id}", response_model=dict)
async def get_experiment(
    exp_id: int,
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Детали эксперимента с накопленными результатами (стримы по вариантам)."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        engine = get_sync_engine()
        if not engine:
            raise HTTPException(status_code=404, detail="Database not available")
        with engine.connect() as conn:
            row = conn.execute(
                text("""
                    SELECT id, name, variable, variant_a_params, variant_b_params, genre, sample_size,
                           status, winner, p_value, effect_size, result_applied, created_at, evaluated_at, applied_at
                    FROM ab_experiments WHERE id = :eid
                """),
                {"eid": exp_id},
            ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Experiment not found")
        out = _experiment_to_dict(row)
        with engine.connect() as conn:
            streams_a = conn.execute(
                text("""
                    SELECT COALESCE(SUM(rs.spotify_plays + rs.apple_plays + rs.youtube_plays), 0)::BIGINT
                    FROM ab_experiment_tracks t
                    LEFT JOIN rotation_snapshots rs ON rs.track_id = t.track_id
                    WHERE t.experiment_id = :eid AND t.variant = 'A'
                """),
                {"eid": exp_id},
            ).scalar() or 0
            streams_b = conn.execute(
                text("""
                    SELECT COALESCE(SUM(rs.spotify_plays + rs.apple_plays + rs.youtube_plays), 0)::BIGINT
                    FROM ab_experiment_tracks t
                    LEFT JOIN rotation_snapshots rs ON rs.track_id = t.track_id
                    WHERE t.experiment_id = :eid AND t.variant = 'B'
                """),
                {"eid": exp_id},
            ).scalar() or 0
        out["streams_a"] = streams_a
        out["streams_b"] = streams_b
        return out
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{exp_id}/results", response_model=dict)
async def get_experiment_results(
    exp_id: int,
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Статистические результаты (p_value, effect_size, winner) — после evaluate."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        engine = get_sync_engine()
        if not engine:
            raise HTTPException(status_code=404, detail="Database not available")
        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT winner, p_value, effect_size, evaluated_at FROM ab_experiments WHERE id = :eid"),
                {"eid": exp_id},
            ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Experiment not found")
        return {
            "experiment_id": exp_id,
            "winner": row[0],
            "p_value": float(row[1]) if row[1] is not None else None,
            "effect_size": float(row[2]) if row[2] is not None else None,
            "evaluated_at": row[3].isoformat() if row[3] and hasattr(row[3], "isoformat") else str(row[3]),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{exp_id}/evaluate", response_model=dict)
async def evaluate_experiment(
    exp_id: int,
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Запустить оценку эксперимента (Mann-Whitney, Cohen's d)."""
    return _get_manager().evaluate_experiment(exp_id)


@router.post("/{exp_id}/apply", response_model=dict)
async def apply_winner(
    exp_id: int,
    _api_key=Depends(get_current_api_key),
) -> dict[str, Any]:
    """Применить параметры победителя в жанровый конфиг."""
    return _get_manager().apply_winner(exp_id)
