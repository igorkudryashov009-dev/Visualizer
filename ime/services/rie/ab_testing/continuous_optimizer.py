"""
PROMPT-30: ContinuousParamOptimizer — еженедельное планирование A/B экспериментов по SHAP importance.
"""
from __future__ import annotations

import os
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


def _get_shap_importance_and_variance(genre: str) -> list[tuple[str, float, float]]:
    """
    Анализирует SHAP importance последней версии модели для жанра.
    Возвращает список (feature_name, importance, variance) для топ признаков.
    Заглушка: в проде — загрузка из MLflow/артефактов модели.
    """
    try:
        from ime.ml.training.rotation_model_trainer import RotationModelTrainer
        trainer = RotationModelTrainer()
        # Заглушка: типичные параметры для вариации
        defaults = [
            ("bpm", 0.25, 0.02),
            ("energy", 0.20, 0.03),
            ("duration_sec", 0.15, 0.01),
            ("lufs", 0.12, 0.01),
            ("instrumental", 0.10, 0.05),
        ]
        return [(n, imp, var) for n, imp, var in defaults[:5]]
    except Exception as e:
        logger.warning("shap_importance_unavailable", genre=genre, error=str(e))
    return [
        ("bpm", 0.25, 0.02),
        ("energy", 0.20, 0.03),
        ("duration_sec", 0.15, 0.01),
    ]


def _get_current_param_value(genre: str, param_name: str) -> float:
    """Текущее значение параметра из composition_defaults или дефолт."""
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        from sqlalchemy import text
        engine = get_sync_engine()
        if engine:
            with engine.connect() as conn:
                row = conn.execute(
                    text("SELECT param_value FROM composition_defaults WHERE genre_key = :g AND param_name = :p"),
                    {"g": genre, "p": param_name},
                ).fetchone()
                if row:
                    return float(row[0])
    except Exception:
        pass
    defaults: dict[str, float] = {"bpm": 120, "energy": 0.5, "duration_sec": 180, "lufs": -14, "instrumental": 0}
    return defaults.get(param_name, 100.0)


class ContinuousParamOptimizer:
    """
    Каждую неделю: анализ SHAP importance, выбор топ-3 признаков по importance и variance,
    создание A/B экспериментов с вариацией ±10% от текущего значения.
    """

    def __init__(self, experiment_manager: Any = None):
        from ime.services.rie.ab_testing.experiment_manager import ABExperimentManager
        self._manager = experiment_manager or ABExperimentManager()
        self._top_n = 3
        self._variation_pct = 0.10

    def schedule_weekly_experiments(self, genre: str) -> list[dict[str, Any]]:
        """
        Анализирует SHAP importance, выбирает топ-3 признака с наибольшей importance и variance,
        для каждого создаёт ABExperiment с вариацией ±10% от текущего значения.
        """
        features = _get_shap_importance_and_variance(genre)
        if not features:
            return []
        # Сортируем по importance * (1 + variance) — перспективные для оптимизации
        ranked = sorted(features, key=lambda x: x[1] * (1 + x[2]), reverse=True)[: self._top_n]
        created = []
        for param_name, importance, _ in ranked:
            current = _get_current_param_value(genre, param_name)
            delta = current * self._variation_pct
            variant_a_params = {param_name: current - delta}
            variant_b_params = {param_name: current + delta}
            try:
                result = self._manager.create_experiment(
                    name=f"weekly_{genre}_{param_name}_{_week_suffix()}",
                    variable=param_name,
                    variant_a_params=variant_a_params,
                    variant_b_params=variant_b_params,
                    genre=genre,
                    sample_size=5,
                )
                created.append({"experiment_id": result["experiment_id"], "variable": param_name})
            except Exception as e:
                logger.warning("schedule_experiment_failed", genre=genre, variable=param_name, error=str(e))
        logger.info("schedule_weekly_experiments_done", genre=genre, created=len(created))
        return created


def _week_suffix() -> str:
    from datetime import datetime
    return datetime.utcnow().strftime("%Y%W")
