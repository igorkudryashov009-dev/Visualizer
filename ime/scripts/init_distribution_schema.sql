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

-- PROMPT-24: Социальные посты кампании (ContentCalendar, Celery Beat каждые 15 мин)
CREATE TABLE IF NOT EXISTS social_posts_scheduled (
    id               BIGSERIAL PRIMARY KEY,
    track_id         TEXT NOT NULL,
    platform         VARCHAR(32) NOT NULL,
    scheduled_at     TIMESTAMPTZ NOT NULL,
    content          TEXT,
    media_path       TEXT,
    status           VARCHAR(32) NOT NULL DEFAULT 'pending',
    post_type        VARCHAR(32) DEFAULT 'post',
    day_offset       INT DEFAULT 0,
    external_post_id TEXT,
    created_at       TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_social_posts_scheduled_pending ON social_posts_scheduled(scheduled_at) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS ix_social_posts_scheduled_track ON social_posts_scheduled(track_id);
