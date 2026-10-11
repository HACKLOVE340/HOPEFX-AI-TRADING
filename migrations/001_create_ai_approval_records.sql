-- Durable approval records. Apply this migration to the configured approval database.
-- The runtime store repeats this DDL with IF NOT EXISTS for safe local bootstrap.
CREATE TABLE ai_approval_records (
    ref TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    parameters_hash TEXT NOT NULL,
    requester TEXT NOT NULL,
    scope TEXT NOT NULL,
    binding_hash TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    revoked_at REAL,
    revoked_by TEXT
);

CREATE INDEX ix_ai_approval_records_expiry
    ON ai_approval_records (expires_at);
