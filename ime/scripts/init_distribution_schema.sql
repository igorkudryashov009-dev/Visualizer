-- PROMPT-22: Таблица счётчика ISRC для дистрибуции (ime/services/distribution/isrc_manager.py)
-- PROMPT-23: Таблица запланированных и отправленных Spotify Editorial питчей
-- Выполнить: psql $DATABASE_URL -f ime/scripts/init_distribution_schema.sql

CREATE TABLE IF NOT EXISTS isrc_counter (
    id                TEXT PRIMARY KEY DEFAULT 'default',
    next_designation   BIGINT NOT NULL DEFAULT 1,
    updated_at         TIMESTAMPTZ DEFAULT NOW()
);

-- spotify_pitches: статусы питчей (scheduled → submitting → pending → accepted/rejected)
-- Для PitchTracker нужна колонка tracks.spotify_uri (URI трека после дистрибуции в Spotify)
CREATE TABLE IF NOT EXISTS spotify_pitches (
    track_id      TEXT PRIMARY KEY,
    status        VARCHAR(32) NOT NULL DEFAULT 'scheduled',
    scheduled_at  TIMESTAMPTZ,
    submitted_at  TIMESTAMPTZ,
    updated_at    TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_spotify_pitches_status ON spotify_pitches(status);
CREATE INDEX IF NOT EXISTS ix_spotify_pitches_scheduled_at ON spotify_pitches(scheduled_at) WHERE status = 'scheduled';
