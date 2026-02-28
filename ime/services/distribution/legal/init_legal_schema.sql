-- PROMPT-29: Таблицы для copyright protection и DMCA monitoring.
-- audio_fingerprints: chromaprint для треков (fingerprint_catalog).
CREATE TABLE IF NOT EXISTS audio_fingerprints (
    track_id VARCHAR(255) PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_audio_fingerprints_computed_at
ON audio_fingerprints (computed_at);

-- dmca_claims: записи об обнаруженных copyright claims (DMCAMonitor).
CREATE TABLE IF NOT EXISTS dmca_claims (
    id SERIAL PRIMARY KEY,
    track_id VARCHAR(255) NOT NULL,
    claim_type VARCHAR(64) NOT NULL,
    claimant VARCHAR(255),
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status VARCHAR(32) NOT NULL DEFAULT 'detected'
);

CREATE INDEX IF NOT EXISTS ix_dmca_claims_track_id ON dmca_claims (track_id);
CREATE INDEX IF NOT EXISTS ix_dmca_claims_detected_at ON dmca_claims (detected_at DESC);
