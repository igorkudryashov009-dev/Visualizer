"""
PROMPT-30: ABExperimentManager — создание экспериментов, оценка (Mann-Whitney, Cohen's d), применение победителя.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

MIN_STREAMS_PER_VARIANT = 10_000
P_VALUE_THRESHOLD = 0.05
EFFECT_SIZE_THRESHOLD = 0.2  # small effect


def _get_engine():
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        return get_sync_engine()
    except Exception:
        return None


class ABExperimentManager:
    """
    Создание A/B экспериментов, запуск генераций с override_params,
    оценка по rotation_score из RotationSnapshot (Mann-Whitney U, Cohen's d),
    применение победителя в composition_defaults.
    """

    def __init__(self):
        self._engine = _get_engine()

    def create_experiment(
        self,
        name: str,
        variable: str,
        variant_a_params: dict[str, Any],
        variant_b_params: dict[str, Any],
        genre: str,
        sample_size: int = 5,
    ) -> dict[str, Any]:
        """
        Создаёт запись ABExperiment в PostgreSQL и запускает sample_size Celery задач
        для варианта A и sample_size для B с соответствующими params_override.
        """
        if not self._engine:
            raise RuntimeError("Database not available")
        from sqlalchemy import text
        with self._engine.begin() as conn:
            row = conn.execute(
                text("""
                    INSERT INTO ab_experiments (name, variable, variant_a_params, variant_b_params, genre, sample_size, status)
                    VALUES (:name, :variable, :va, :vb, :genre, :sample_size, 'running')
                    RETURNING id
                """),
                {
                    "name": name,
                    "variable": variable,
                    "va": json.dumps(variant_a_params),
                    "vb": json.dumps(variant_b_params),
                    "genre": genre,
                    "sample_size": sample_size,
                },
            ).fetchone()
            exp_id = row[0]

        from ime.apps.worker.tasks.generation_tasks import generate_track_task
        track_ids_a = []
        track_ids_b = []
        for i in range(sample_size):
            tid_a = f"ab_{exp_id}_A_{uuid.uuid4().hex[:8]}"
            tid_b = f"ab_{exp_id}_B_{uuid.uuid4().hex[:8]}"
            track_ids_a.append(tid_a)
            track_ids_b.append(tid_b)
            generate_track_task.delay(
                {"track_id": tid_a, "genre_key": genre, "params_override": variant_a_params},
                webhook_url=None,
            )
            generate_track_task.delay(
                {"track_id": tid_b, "genre_key": genre, "params_override": variant_b_params},
                webhook_url=None,
            )

        with self._engine.begin() as conn:
            for tid in track_ids_a:
                conn.execute(
                    text("INSERT INTO ab_experiment_tracks (experiment_id, track_id, variant) VALUES (:eid, :tid, 'A') ON CONFLICT DO NOTHING"),
                    {"eid": exp_id, "tid": tid},
                )
            for tid in track_ids_b:
                conn.execute(
                    text("INSERT INTO ab_experiment_tracks (experiment_id, track_id, variant) VALUES (:eid, :tid, 'B') ON CONFLICT DO NOTHING"),
                    {"eid": exp_id, "tid": tid},
                )

        logger.info("ab_experiment_created", experiment_id=exp_id, name=name, genre=genre, sample_size=sample_size)
        return {"experiment_id": exp_id, "name": name, "track_ids_a": track_ids_a, "track_ids_b": track_ids_b}

    def evaluate_experiment(self, exp_id: int) -> dict[str, Any]:
        """
        Когда оба варианта набрали минимум 10K стримов: собирает rotation_score из RotationSnapshot,
        применяет Mann-Whitney U и Cohen's d. При p_value < 0.05 и effect_size > 0.2 объявляет победителя.
        """
        if not self._engine:
            return {"experiment_id": exp_id, "evaluated": False, "reason": "no_db"}
        from sqlalchemy import text

        with self._engine.connect() as conn:
            streams_a = conn.execute(
                text("""
                    SELECT COALESCE(SUM(rs.spotify_plays + rs.apple_plays + rs.youtube_plays), 0)::BIGINT
                    FROM ab_experiment_tracks t
                    JOIN rotation_snapshots rs ON rs.track_id = t.track_id
                    WHERE t.experiment_id = :eid AND t.variant = 'A'
                """),
                {"eid": exp_id},
            ).scalar() or 0
            streams_b = conn.execute(
                text("""
                    SELECT COALESCE(SUM(rs.spotify_plays + rs.apple_plays + rs.youtube_plays), 0)::BIGINT
                    FROM ab_experiment_tracks t
                    JOIN rotation_snapshots rs ON rs.track_id = t.track_id
                    WHERE t.experiment_id = :eid AND t.variant = 'B'
                """),
                {"eid": exp_id},
            ).scalar() or 0

        if streams_a < MIN_STREAMS_PER_VARIANT or streams_b < MIN_STREAMS_PER_VARIANT:
            return {
                "experiment_id": exp_id,
                "evaluated": False,
                "streams_a": streams_a,
                "streams_b": streams_b,
                "min_required": MIN_STREAMS_PER_VARIANT,
            }

        with self._engine.connect() as conn:
            rs_a = conn.execute(
                text("""
                    SELECT DISTINCT ON (t.track_id) rs.predicted_rs
                    FROM ab_experiment_tracks t
                    JOIN rotation_snapshots rs ON rs.track_id = t.track_id
                    WHERE t.experiment_id = :eid AND t.variant = 'A' AND rs.predicted_rs IS NOT NULL
                    ORDER BY t.track_id, rs.snapshot_at DESC
                """),
                {"eid": exp_id},
            ).fetchall()
            rs_b = conn.execute(
                text("""
                    SELECT DISTINCT ON (t.track_id) rs.predicted_rs
                    FROM ab_experiment_tracks t
                    JOIN rotation_snapshots rs ON rs.track_id = t.track_id
                    WHERE t.experiment_id = :eid AND t.variant = 'B' AND rs.predicted_rs IS NOT NULL
                    ORDER BY t.track_id, rs.snapshot_at DESC
                """),
                {"eid": exp_id},
            ).fetchall()

        scores_a = [float(r[0]) for r in (rs_a or [])]
        scores_b = [float(r[0]) for r in (rs_b or [])]
        if len(scores_a) < 2 or len(scores_b) < 2:
            return {"experiment_id": exp_id, "evaluated": False, "reason": "insufficient_data"}

        try:
            from scipy import stats
            u_stat, p_value = stats.mannwhitneyu(scores_a, scores_b, alternative="two-sided")
            n1, n2 = len(scores_a), len(scores_b)
            m1, m2 = sum(scores_a) / n1, sum(scores_b) / n2
            s1 = (sum((x - m1) ** 2 for x in scores_a) / n1) ** 0.5 if n1 else 0
            s2 = (sum((x - m2) ** 2 for x in scores_b) / n2) ** 0.5 if n2 else 0
            pooled_std = ((s1 * s1 + s2 * s2) / 2) ** 0.5 if (s1 or s2) else 1e-9
            effect_size = abs(m1 - m2) / pooled_std if pooled_std else 0
        except ImportError:
            p_value = 1.0
            effect_size = 0.0

        winner = None
        if p_value < P_VALUE_THRESHOLD and effect_size > EFFECT_SIZE_THRESHOLD:
            winner = "A" if sum(scores_a) / len(scores_a) > sum(scores_b) / len(scores_b) else "B"

        with self._engine.begin() as conn:
            conn.execute(
                text("""
                    UPDATE ab_experiments
                    SET winner = :winner, p_value = :p_value, effect_size = :effect_size,
                        status = CASE WHEN :winner IS NOT NULL THEN 'completed' ELSE status END,
                        evaluated_at = NOW()
                    WHERE id = :eid
                """),
                {"eid": exp_id, "winner": winner, "p_value": p_value, "effect_size": effect_size},
            )

        logger.info("ab_experiment_evaluated", experiment_id=exp_id, winner=winner, p_value=p_value, effect_size=effect_size)
        return {
            "experiment_id": exp_id,
            "evaluated": True,
            "winner": winner,
            "p_value": round(p_value, 4),
            "effect_size": round(effect_size, 4),
            "mean_a": round(sum(scores_a) / len(scores_a), 2),
            "mean_b": round(sum(scores_b) / len(scores_b), 2),
        }

    def apply_winner(self, exp_id: int) -> dict[str, Any]:
        """
        Применяет параметры победителя в composition_defaults для жанра эксперимента.
        Устанавливает result_applied=True.
        """
        if not self._engine:
            return {"experiment_id": exp_id, "applied": False}
        from sqlalchemy import text

        with self._engine.connect() as conn:
            row = conn.execute(
                text("SELECT winner, genre, variant_a_params, variant_b_params, result_applied FROM ab_experiments WHERE id = :eid"),
                {"eid": exp_id},
            ).fetchone()
        if not row:
            return {"experiment_id": exp_id, "applied": False, "reason": "not_found"}
        winner, genre, va, vb, already = row[0], row[1], row[2], row[3], row[4]
        if already:
            return {"experiment_id": exp_id, "applied": True, "already_applied": True}
        if winner not in ("A", "B"):
            return {"experiment_id": exp_id, "applied": False, "reason": "no_winner"}

        params = json.loads(va) if winner == "A" else json.loads(vb)
        with self._engine.begin() as conn:
            for key, value in params.items():
                conn.execute(
                    text("""
                        INSERT INTO composition_defaults (genre_key, param_name, param_value, updated_at)
                        VALUES (:genre, :name, :value, NOW())
                        ON CONFLICT (genre_key, param_name) DO UPDATE SET param_value = EXCLUDED.param_value, updated_at = NOW()
                    """),
                    {"genre": genre, "name": key, "value": str(value)},
                )
            conn.execute(
                text("UPDATE ab_experiments SET result_applied = TRUE, applied_at = NOW() WHERE id = :eid"),
                {"eid": exp_id},
            )

        logger.info("ab_winner_applied", experiment_id=exp_id, winner=winner, genre=genre, params=list(params.keys()))
        return {"experiment_id": exp_id, "applied": True, "winner": winner, "genre": genre}
