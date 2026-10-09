# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CA-18 failing-first vertical slice for the safe local reference adapter."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from ai.capabilities.audit import InvocationAuditWriter
from ai.capabilities.broker import BrokerContext, action_for
from ai.capabilities.contracts import InvokeRequest
from compliance.compliance_manager import ComplianceManager
from database.models import AuditLogEntry

REPO = Path(__file__).resolve().parents[2]


def test_reference_catalog_is_searchable_and_does_not_install_anything():
    from ai.capabilities.catalog import search_catalog

    rows = search_catalog("ahmia")
    assert len(rows) == 1
    row = rows[0]
    assert row.adapter_id == "reference.ahmia"
    assert row.kind == "reference"
    assert row.install_side_effect is False
    assert row.official_uri == "https://ahmia.fi/"


def test_reference_vertical_slice_status_invoke_provenance_and_audit(tmp_path):
    from ai.capabilities.reference import build_reference_broker

    engine = create_engine(f"sqlite:///{tmp_path / 'capability.sqlite'}")
    AuditLogEntry.__table__.create(engine)
    factory = sessionmaker(engine)
    try:
        broker = build_reference_broker()
        status = broker.status_view("reference.ahmia")
        assert status.state == "healthy"
        assert status.health == "healthy"
        assert status.execution_class == "read_only"
        assert status.quota_requirement == "none"

        result = broker.invoke_audited_enveloped(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=BrokerContext(
                requester="operator-1",
                context_id="test:reference",
                allowed_actions=frozenset({action_for("reference.ahmia", "lookup")}),
            ),
            agent_id="agent-1",
            audit_writer=InvocationAuditWriter.from_compliance(ComplianceManager(factory)),
        )
        assert result.ok is True
        assert result.observation.sources[0].source_id == "ahmia"
        assert result.observation.sources[0].uri == "https://ahmia.fi/"
        assert result.observation.data["kind"] == "official_reference"
        assert "UNTRUSTED DATA" in result.as_prompt_data()

        with factory() as session:
            rows = session.scalars(select(AuditLogEntry).order_by(AuditLogEntry.id)).all()
            payloads = [json.loads(row.data_json) for row in rows]
            assert [payload["status"] for payload in payloads] == ["started", "success"]
            assert payloads[-1]["inputs"] == {"section": "[REDACTED]"}
    finally:
        engine.dispose()


def test_status_cli_explains_reference_capability_without_invoking_it():
    result = subprocess.run(  # nosec B603 -- fixed project-owned script argv
        [sys.executable, "scripts/capability_status.py", "reference.ahmia"],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["adapter_id"] == "reference.ahmia"
    assert payload["state"] == "healthy"
    assert payload["health"] == "healthy"
    assert payload["execution_class"] == "read_only"
