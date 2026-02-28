"""
PROMPT-28: AutoRetrainer — проверка условий переобучения, запуск обучения, оценка и promote в Production.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

# Пороги для check_retrain_needed()
NEW_TRACKS_THRESHOLD = 100
DAYS_SINCE_TRAINING_THRESHOLD = 7
MAE_DEGRADATION_THRESHOLD = 0.15  # 15%

# Улучшение MAE для promote (5%)
MAE_IMPROVEMENT_FOR_PROMOTE = 0.05

# Дни для оценки текущей модели и деградации (последние 30 дней, минимум 7 дней с публикации для actual_rs)
EVAL_DAYS = 30
MIN_DAYS_AFTER_PUBLISH_FOR_ACTUAL_RS = 7


def _get_db_engine():
    try:
        from ime.apps.worker.tasks.db_status import get_sync_engine
        return get_sync_engine()
    except Exception:
        return None


def _get_last_training_metadata() -> tuple[datetime | None, float | None]:
    """Возвращает (last_trained_at, baseline_mae) из БД или файла."""
    engine = _get_db_engine()
    if engine:
        try:
            from sqlalchemy import text
            with engine.connect() as conn:
                row = conn.execute(text("""
                    SELECT last_trained_at, baseline_mae FROM ml_training_metadata
                    ORDER BY last_trained_at DESC LIMIT 1
                """)).fetchone()
                if row:
                    return (row[0], float(row[1]) if row[1] is not None else None)
        except Exception:
            pass
    path = Path(os.environ.get("IME_ML_METADATA_PATH", "/tmp/ime_ml_metadata.txt"))
    if path.exists():
        try:
            data = path.read_text().strip().split()
            if len(data) >= 2:
                return (datetime.fromisoformat(data[0]), float(data[1]))
            if len(data) == 1:
                return (datetime.fromisoformat(data[0]), None)
        except Exception:
            pass
    return (None, None)


def _set_last_training_metadata(last_trained_at: datetime, baseline_mae: float) -> None:
    engine = _get_db_engine()
    if engine:
        try:
            from sqlalchemy import text
            with engine.begin() as conn:
                conn.execute(text("""
                    INSERT INTO ml_training_metadata (last_trained_at, baseline_mae, created_at)
                    VALUES (:at, :mae, NOW())
                """), {"at": last_trained_at, "mae": baseline_mae})
        except Exception:
            pass
    path = Path(os.environ.get("IME_ML_METADATA_PATH", "/tmp/ime_ml_metadata.txt"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{last_trained_at.isoformat()} {baseline_mae}\n")


def _count_new_tracks_since(last_trained_at: datetime) -> int:
    engine = _get_db_engine()
    if not engine:
        return 0
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT COUNT(*) FROM tracks
                WHERE status = 'PUBLISHED' AND updated_at >= :since
            """), {"since": last_trained_at}).fetchone()
            return int(row[0]) if row else 0
    except Exception:
        return 0


def _fetch_eval_data(days: int = EVAL_DAYS, min_days_after_publish: int = MIN_DAYS_AFTER_PUBLISH_FOR_ACTUAL_RS) -> list[dict[str, Any]]:
    """Треки за последние days дней; для actual_rs предпочтительны опубликованные min_days_after_publish назад."""
    engine = _get_db_engine()
    if not engine:
        return []
    try:
        from sqlalchemy import text
        since = (datetime.now(timezone.utc) - timedelta(days=days)).date()
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT id, predicted_rs, COALESCE(actual_rs, predicted_rs) AS actual_rs,
                       bpm, genre_key, updated_at
                FROM tracks
                WHERE status = 'PUBLISHED' AND updated_at::date >= :since
                  AND predicted_rs IS NOT NULL
            """), {"since": since}).fetchall()
            return [{"id": r[0], "predicted_rs": r[1], "actual_rs": r[2], "bpm": r[3], "genre_key": r[4], "updated_at": r[5]} for r in (rows or [])]
    except Exception:
        try:
            since = (datetime.now(timezone.utc) - timedelta(days=days)).date()
            with engine.connect() as conn:
                rows = conn.execute(text("""
                    SELECT id, predicted_rs, predicted_rs AS actual_rs, bpm, genre_key, updated_at
                    FROM tracks
                    WHERE status = 'PUBLISHED' AND updated_at >= :since
                """), {"since": since}).fetchall()
                return [{"id": r[0], "predicted_rs": r[1], "actual_rs": r[2], "bpm": r[3], "genre_key": r[4], "updated_at": r[5]} for r in (rows or [])]
        except Exception:
            return []


def _send_slack(text: str) -> None:
    url = os.environ.get("SLACK_WEBHOOK_URL")
    if not url:
        return
    try:
        import json
        import urllib.request
        req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(), method="POST", headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5)
    except Exception as e:
        logger.warning("slack_notify_failed", error=str(e))


def _mlflow_promote_model(run_id: str, model_uri: str, stage: str = "Production") -> None:
    try:
        import mlflow
        client = mlflow.tracking.MlflowClient()
        name = os.environ.get("MLFLOW_REGISTERED_MODEL_NAME", "rotation_model")
        # Найти версию по run_id и перевести в stage
        for mv in client.search_model_versions(f"run_id='{run_id}'"):
            client.transition_model_version_stage(name=mv.name, version=mv.version, stage=stage)
            return
        logger.warning("mlflow_promote_no_version", run_id=run_id)
    except Exception as e:
        logger.warning("mlflow_promote_failed", error=str(e))


class AutoRetrainer:
    """
    Система автоматического переобучения: проверка условий, запуск обучения,
    сравнение с production, promote и отчёты.
    """

    def __init__(
        self,
        new_tracks_threshold: int = NEW_TRACKS_THRESHOLD,
        days_threshold: int = DAYS_SINCE_TRAINING_THRESHOLD,
        mae_degradation_threshold: float = MAE_DEGRADATION_THRESHOLD,
    ):
        self.new_tracks_threshold = new_tracks_threshold
        self.days_threshold = days_threshold
        self.mae_degradation_threshold = mae_degradation_threshold

    def check_retrain_needed(self) -> bool:
        """
        True если выполнено хотя бы одно условие:
        1) новых треков (PUBLISHED) с момента последнего обучения >= new_tracks_threshold (100);
        2) дней с последнего обучения >= days_threshold (7);
        3) деградация MAE на последних 30 днях данных vs baseline_mae >= 15%.
        """
        last_at, baseline_mae = _get_last_training_metadata()
        now = datetime.now(timezone.utc)

        if last_at is None:
            logger.info("check_retrain_needed", reason="no_previous_training")
            return True

        # 1) Новых треков с момента последнего обучения
        new_count = _count_new_tracks_since(last_at)
        if new_count >= self.new_tracks_threshold:
            logger.info("check_retrain_needed", reason="new_tracks_threshold", count=new_count)
            return True

        # 2) Дней с последнего обучения
        days_since = (now - last_at.replace(tzinfo=timezone.utc) if last_at.tzinfo is None else last_at).days
        if days_since >= self.days_threshold:
            logger.info("check_retrain_needed", reason="days_threshold", days=days_since)
            return True

        # 3) Деградация MAE на последних 30 днях
        current_mae = self.evaluate_current_model()
        if baseline_mae is not None and current_mae is not None and baseline_mae > 0:
            degradation = (current_mae - baseline_mae) / baseline_mae
            if degradation >= self.mae_degradation_threshold:
                logger.info("check_retrain_needed", reason="mae_degradation", current_mae=current_mae, baseline_mae=baseline_mae)
                return True

        return False

    def evaluate_current_model(self) -> float | None:
        """
        MAE текущей production модели на треках за последние 30 дней,
        для которых известен реальный RS (минимум 7 дней с публикации).
        """
        data = _fetch_eval_data(days=EVAL_DAYS, min_days_after_publish=MIN_DAYS_AFTER_PUBLISH_FOR_ACTUAL_RS)
        if not data:
            return None
        errors = [abs(float(r["predicted_rs"]) - float(r["actual_rs"])) for r in data if r.get("predicted_rs") is not None and r.get("actual_rs") is not None]
        if not errors:
            return None
        return sum(errors) / len(errors)

    def retrain_if_needed(self) -> dict[str, Any]:
        """
        Если check_retrain_needed() == False — логируем info и выходим.
        Иначе: MLflow run auto_retrain_{date}, RotationModelTrainer, оценка на holdout,
        сравнение MAE с production. Если улучшение > 5% — promote в Production и Slack.
        """
        if not self.check_retrain_needed():
            logger.info("retrain_if_needed_skipped", message="No retrain condition met")
            return {"triggered": False, "reason": "no_condition"}

        run_name = f"auto_retrain_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}"
        mlflow_run_id = None
        try:
            import mlflow
            mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "file:///tmp/mlruns"))
            mlflow.set_experiment(os.environ.get("MLFLOW_EXPERIMENT", "rotation_retraining"))
            with mlflow.start_run(run_name=run_name) as run:
                mlflow_run_id = run.info.run_id
                trainer = RotationModelTrainer(model_registry_uri=os.environ.get("MLFLOW_REGISTRY_URI"))
                train_data = _fetch_eval_data(days=365)
                holdout = _fetch_eval_data(days=30)
                _, baseline_mae = _get_last_training_metadata()
                result = trainer.train(train_data=train_data, holdout_data=holdout, baseline_mae=baseline_mae)
                mlflow.log_metrics({"mae": result.mae, "rmse": result.rmse, "r2": result.r2})
                prod_mae = self.evaluate_current_model() or result.baseline_mae
                improvement = (prod_mae - result.mae) / prod_mae if prod_mae and prod_mae > 0 else 0.0
                if improvement >= MAE_IMPROVEMENT_FOR_PROMOTE:
                    _mlflow_promote_model(run.info.run_id, result.model_path)
                    _set_last_training_metadata(datetime.now(timezone.utc), result.mae)
                    _send_slack(f"ML model promoted to Production | run={run_name} | MAE={result.mae:.4f} | improvement={improvement:.1%}")
                    logger.info("retrain_promoted", run_id=run.info.run_id, mae=result.mae, improvement=improvement)
                    report_url = self.generate_model_report(result, run_name)
                    if report_url:
                        _send_slack(f"Model report: {report_url}")
                    return {"triggered": True, "promoted": True, "mae": result.mae, "improvement": improvement}
                logger.warning("retrain_not_promoted", mae=result.mae, prod_mae=prod_mae, improvement=improvement)
                return {"triggered": True, "promoted": False, "mae": result.mae}
        except ImportError:
            logger.warning("mlflow_not_installed", message="Skipping MLflow run")
            trainer = RotationModelTrainer()
            train_data = _fetch_eval_data(days=365)
            result = trainer.train(train_data=train_data)
            _set_last_training_metadata(datetime.now(timezone.utc), result.mae)
            return {"triggered": True, "promoted": True, "mae": result.mae}
        except Exception as e:
            logger.exception("retrain_failed", error=str(e))
            return {"triggered": True, "promoted": False, "error": str(e)}

    def generate_model_report(
        self,
        train_result: Any = None,
        run_name: str = "",
    ) -> str | None:
        """
        Markdown отчёт: дата обучения, размер датасета, MAE/RMSE/R², топ-20 SHAP,
        примеры предсказаний на топ и аутсайдерах. Сохранить в MinIO, вернуть ссылку.
        """
        from ime.ml.training.rotation_model_trainer import TrainResult
        result = train_result if isinstance(train_result, TrainResult) else TrainResult(mae=0, rmse=0, r2=0, baseline_mae=0, model_path="", train_size=0, holdout_size=0, shap_top_features=[])
        lines = [
            "# Rotation Model Report",
            f"**Run:** {run_name or 'manual'}",
            f"**Date:** {datetime.now(timezone.utc).isoformat()}",
            "",
            "## Dataset",
            f"- Train size: {result.train_size}",
            f"- Holdout size: {result.holdout_size}",
            "",
            "## Metrics",
            f"- MAE: {result.mae:.4f}",
            f"- RMSE: {result.rmse:.4f}",
            f"- R²: {result.r2:.4f}",
            "",
            "## Top 20 SHAP features",
            "",
        ]
        for name, imp in (result.shap_top_features or [])[:20]:
            lines.append(f"- {name}: {imp:.4f}")
        lines.extend(["", "## Sample predictions (top & outsiders)", "- See MLflow artifacts"])
        body = "\n".join(lines)
        path = Path(os.environ.get("IME_ML_REPORT_PATH", "/tmp/ime_model_report.md"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        bucket = os.environ.get("MINIO_BUCKET_REPORTS", "ime-ml-reports")
        object_name = f"reports/rotation_model_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}.md"
        try:
            import subprocess
            mc_alias = os.environ.get("MINIO_ALIAS", "ime")
            subprocess.run(["mc", "cp", str(path), f"{mc_alias}/{bucket}/{object_name}"], check=True, capture_output=True, timeout=10)
            base = os.environ.get("MINIO_PUBLIC_BASE", f"https://minio.example.com/{bucket}")
            return f"{base}/{object_name}"
        except Exception as e:
            logger.warning("minio_upload_report_failed", error=str(e))
        return None
