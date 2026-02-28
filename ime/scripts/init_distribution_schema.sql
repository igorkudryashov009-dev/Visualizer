-- PROMPT-22: Таблица счётчика ISRC для дистрибуции (ime/services/distribution/isrc_manager.py)
-- Формат ISRC: {country_code}{registrant_code}{year}{designation_5digits}, например USIME26XXXXX
-- Выполнить: psql $DATABASE_URL -f ime/scripts/init_distribution_schema.sql

CREATE TABLE IF NOT EXISTS isrc_counter (
    id                TEXT PRIMARY KEY DEFAULT 'default',
    next_designation   BIGINT NOT NULL DEFAULT 1,
    updated_at         TIMESTAMPTZ DEFAULT NOW()
);
