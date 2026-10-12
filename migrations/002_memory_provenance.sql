-- Unified memory evidence and deletion closure.
-- Apply after 001_create_ai_approval_records.sql. All payloads remain in their
-- owning stores; this migration records the cross-store identity and tombstone.
CREATE TABLE IF NOT EXISTS memory_evidence_envelopes (
    tenant_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    source TEXT NOT NULL,
    record_id TEXT NOT NULL,
    version TEXT NOT NULL,
    digest TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    deleted_at TEXT,
    PRIMARY KEY (tenant_id, scope, source, record_id)
);

CREATE INDEX IF NOT EXISTS ix_memory_evidence_lookup
    ON memory_evidence_envelopes (tenant_id, scope, source, deleted_at);

CREATE TABLE IF NOT EXISTS memory_evidence_tombstones (
    tenant_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    source TEXT NOT NULL,
    record_id TEXT NOT NULL,
    version TEXT NOT NULL,
    digest TEXT NOT NULL,
    deleted_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (tenant_id, scope, source, record_id)
);

CREATE INDEX IF NOT EXISTS ix_memory_tombstones_digest
    ON memory_evidence_tombstones (tenant_id, scope, digest);
