from __future__ import annotations

import pytest

from ai.memory import graph, tiers
from ai.memory.provenance import (
    AVAILABLE,
    EMPTY,
    PARTIAL,
    UNAVAILABLE,
    EvidenceEnvelope,
    TombstoneLedger,
    content_digest,
    hybrid_retrieve,
)


def test_envelope_has_stable_digest_and_rejects_tampering() -> None:
    evidence = EvidenceEnvelope.from_payload(
        {"answer": "paper-only", "n": 1},
        tenant_id="tenant-a",
        scope="session:s-1",
        source="sql",
        version="sql-v1",
        record_id="row-1",
    )
    assert evidence.digest == content_digest(evidence.payload)
    assert evidence.verify()
    with pytest.raises(ValueError, match="digest"):
        EvidenceEnvelope(
            tenant_id=evidence.tenant_id,
            scope=evidence.scope,
            source=evidence.source,
            version=evidence.version,
            digest="0" * 64,
            record_id=evidence.record_id,
            payload=evidence.payload,
        )


def test_hybrid_empty_is_not_unavailable() -> None:
    result = hybrid_retrieve(
        {"sql": [], "vector": [], "graph": [], "cache": [], "summary": []},
        tenant_id="tenant-a",
        scope="operator:o-1",
    )
    assert result.status == EMPTY
    assert result.complete
    assert result.evidence == ()
    assert all(item.status == EMPTY for item in result.sources.values())


def test_hybrid_source_failure_is_unavailable_not_empty() -> None:
    result = hybrid_retrieve(
        {
            "sql": lambda: [],
            "vector": lambda: (_ for _ in ()).throw(ConnectionError("offline")),
        },
        tenant_id="tenant-a",
        scope="operator:o-1",
    )
    assert result.status == UNAVAILABLE
    assert not result.complete
    assert result.sources["vector"].status == UNAVAILABLE
    assert result.sources["vector"].evidence == ()


def test_hybrid_partial_data_never_claims_complete() -> None:
    row = EvidenceEnvelope.from_payload(
        {"id": "r1"},
        tenant_id="tenant-a",
        scope="operator:o-1",
        source="sql",
        version="sql-v1",
        record_id="r1",
    )
    result = hybrid_retrieve(
        {"sql": [row], "summary": lambda: (_ for _ in ()).throw(OSError("summary down"))},
        tenant_id="tenant-a",
        scope="operator:o-1",
    )
    assert result.status == PARTIAL
    assert not result.usable
    assert result.sources["sql"].status == AVAILABLE


def test_cross_tenant_evidence_is_refused_fail_closed() -> None:
    row = EvidenceEnvelope.from_payload(
        {"id": "r1"},
        tenant_id="tenant-b",
        scope="operator:o-1",
        source="sql",
        version="sql-v1",
        record_id="r1",
    )
    result = hybrid_retrieve(
        {"sql": [row]},
        tenant_id="tenant-a",
        scope="operator:o-1",
    )
    assert result.status == UNAVAILABLE
    assert result.sources["sql"].status == UNAVAILABLE
    assert result.evidence == ()


def test_tombstone_filters_stale_payload_and_reports_source_closure() -> None:
    ledger = TombstoneLedger()
    envelopes = [
        EvidenceEnvelope.from_payload(
            {"id": "r1", "source": source},
            tenant_id="tenant-a",
            scope="operator:o-1",
            source=source,
            version=f"{source}-v1",
            record_id="r1",
        )
        for source in ledger.sources
    ]
    for envelope in envelopes:
        ledger.add(envelope)
    result = hybrid_retrieve(
        {envelope.source: [envelope] for envelope in envelopes},
        tenant_id="tenant-a",
        scope="operator:o-1",
        tombstones=ledger,
    )
    assert result.status == EMPTY
    assert all(ledger.closure(tenant_id="tenant-a", scope="operator:o-1", record_id="r1").values())


def test_memory_tier_entries_receive_migration_safe_provenance() -> None:
    tiers.reset_for_testing()
    try:
        entry = tiers.remember(
            "episodic",
            operator="operator-a",
            kind="observation",
            value={"mode": "paper"},
            source="test-fixture",
        )
        assert entry["tenant_id"] == "operator-a"
        assert entry["scope"] == "episodic:operator"
        assert entry["version"] == "memory-v1"
        assert entry["digest"] == content_digest(entry["value"])
    finally:
        tiers.reset_for_testing()


def test_graph_evidence_is_enveloped_and_operator_scoped() -> None:
    graph.reset_for_testing()
    try:
        edge = graph.link("job-1", "produced", "report-1", operator="operator-a", source="fixture")
        rows = graph.evidence(operator="operator-a", tenant_id="tenant-a", scope="project:p-1")
        assert len(rows) == 1
        assert rows[0].source == "graph"
        assert rows[0].tenant_id == "tenant-a"
        assert rows[0].scope == "project:p-1"
        assert rows[0].payload["subject"] == edge.subject
        assert rows[0].verify()
    finally:
        graph.reset_for_testing()


def test_migration_contains_tombstone_primary_key_and_all_sources() -> None:
    from pathlib import Path

    migration = Path(__file__).parents[2] / "migrations" / "002_memory_provenance.sql"
    text = migration.read_text(encoding="utf-8")
    assert "memory_evidence_tombstones" in text
    assert "PRIMARY KEY (tenant_id, scope, source, record_id)" in text
    for source in ("sql", "vector", "graph", "cache", "summary"):
        assert source in Path(__file__).read_text(encoding="utf-8")
