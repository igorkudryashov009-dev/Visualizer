-- PROMPT-21: Таблицы безопасности (docs/security.md)
-- Выполнить: psql $DATABASE_URL -f ime/scripts/init_security_schema.sql

-- api_keys: ключи ime_live_* / ime_test_*, bcrypt, префикс 12 символов
CREATE TABLE IF NOT EXISTS api_keys (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    key_prefix      VARCHAR(12) NOT NULL UNIQUE,
    key_hash        TEXT NOT NULL,
    scopes          TEXT NOT NULL DEFAULT '',
    is_active       BOOLEAN NOT NULL DEFAULT true,
    expires_at      TIMESTAMPTZ,
    last_used_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deactivated_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_api_keys_key_prefix ON api_keys(key_prefix);
CREATE INDEX IF NOT EXISTS ix_api_keys_is_active ON api_keys(is_active);

-- audit_logs: аудит POST/PUT/DELETE (hash тела, не тело)
CREATE TABLE IF NOT EXISTS audit_logs (
    id                  BIGSERIAL PRIMARY KEY,
    timestamp           TIMESTAMPTZ NOT NULL DEFAULT now(),
    api_key_id          VARCHAR(12),
    method              VARCHAR(10) NOT NULL,
    path                TEXT NOT NULL,
    status_code         SMALLINT NOT NULL,
    ip_address          INET,
    user_agent          VARCHAR(512),
    request_body_hash   VARCHAR(64)
);
CREATE INDEX IF NOT EXISTS ix_audit_logs_timestamp ON audit_logs(timestamp);
CREATE INDEX IF NOT EXISTS ix_audit_logs_api_key_id ON audit_logs(api_key_id);
