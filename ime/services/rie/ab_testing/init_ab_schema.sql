-- PROMPT-30: A/B experiments and experiment tracks.
CREATE TABLE IF NOT EXISTS ab_experiments (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    variable VARCHAR(128) NOT NULL,
    variant_a_params JSONB NOT NULL DEFAULT '{}',
    variant_b_params JSONB NOT NULL DEFAULT '{}',
    genre VARCHAR(64) NOT NULL,
    sample_size INT NOT NULL DEFAULT 5,
    status VARCHAR(32) NOT NULL DEFAULT 'running',
    winner VARCHAR(1),
    p_value DOUBLE PRECISION,
    effect_size DOUBLE PRECISION,
    result_applied BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    evaluated_at TIMESTAMPTZ,
    applied_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS ab_experiment_tracks (
    id SERIAL PRIMARY KEY,
    experiment_id INT NOT NULL REFERENCES ab_experiments(id) ON DELETE CASCADE,
    track_id VARCHAR(255) NOT NULL,
    variant VARCHAR(1) NOT NULL CHECK (variant IN ('A', 'B')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(experiment_id, track_id)
);

CREATE INDEX IF NOT EXISTS ix_ab_experiment_tracks_experiment_id ON ab_experiment_tracks(experiment_id);
CREATE INDEX IF NOT EXISTS ix_ab_experiments_status ON ab_experiments(status);
CREATE INDEX IF NOT EXISTS ix_ab_experiments_created_at ON ab_experiments(created_at DESC);

-- Defaults per genre for CompositionTemplate (applied by apply_winner).
CREATE TABLE IF NOT EXISTS composition_defaults (
    genre_key VARCHAR(64) NOT NULL,
    param_name VARCHAR(128) NOT NULL,
    param_value TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (genre_key, param_name)
);
