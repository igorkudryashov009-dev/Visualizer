-- PROMPT-28: Метаданные переобучения ML (AutoRetrainer).
-- Используется для check_retrain_needed() и хранения baseline_mae.
CREATE TABLE IF NOT EXISTS ml_training_metadata (
    id SERIAL PRIMARY KEY,
    last_trained_at TIMESTAMPTZ NOT NULL,
    baseline_mae DOUBLE PRECISION,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_ml_training_metadata_last_trained
ON ml_training_metadata (last_trained_at DESC);
