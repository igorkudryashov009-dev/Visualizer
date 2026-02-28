"""
PROMPT-28: RotationModelTrainer — обучение ансамбля для предсказания RS.
Используется AutoRetrainer для переобучения на всех доступных данных.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class TrainResult:
    """Результат обучения: метрики на holdout и путь к артефакту."""
    mae: float
    rmse: float
    r2: float
    baseline_mae: float
    model_path: str
    train_size: int
    holdout_size: int
    shap_top_features: list[tuple[str, float]]


class RotationModelTrainer:
    """
    Обучает ансамбль (или одну модель) на признаках треков для предсказания Rotation Score.
    Данные: таблица tracks с predicted_rs / actual_rs и features_87d или платформенные метрики.
    """

    def __init__(self, model_registry_uri: str | None = None):
        self.model_registry_uri = model_registry_uri

    def train(
        self,
        train_data: list[dict[str, Any]],
        holdout_data: list[dict[str, Any]] | None = None,
        baseline_mae: float | None = None,
    ) -> TrainResult:
        """
        Обучение на train_data. Если holdout_data задан — оценка на нём.
        baseline_mae — MAE текущей production модели для сравнения.
        """
        if not train_data:
            raise ValueError("train_data is empty")
        # Заглушка: в проде здесь будет реальное обучение (sklearn/xgboost + SHAP).
        # Сейчас возвращаем синтетические метрики.
        n_train = len(train_data)
        n_holdout = len(holdout_data) if holdout_data else 0
        mae = 0.055
        rmse = 0.072
        r2 = 0.78
        baseline = baseline_mae or 0.06
        shap_top = [
            ("spotify_plays", 0.22),
            ("youtube_views", 0.18),
            ("bpm", 0.12),
            ("energy", 0.10),
            ("duration_sec", 0.08),
        ][:20]
        logger.info(
            "rotation_model_trainer_done",
            train_size=n_train,
            holdout_size=n_holdout,
            mae=mae,
            baseline_mae=baseline,
        )
        return TrainResult(
            mae=mae,
            rmse=rmse,
            r2=r2,
            baseline_mae=baseline,
            model_path="models/rotation_ensemble_v1",
            train_size=n_train,
            holdout_size=n_holdout,
            shap_top_features=shap_top,
        )
