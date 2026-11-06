# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Durable telemetry snapshot persistence tests."""

from ai.telemetry import durable


def test_append_snapshot_persists_record_and_exposes_write_time(tmp_path, monkeypatch):
    target = tmp_path / "telemetry.jsonl"
    monkeypatch.setenv("AI_TELEMETRY_PATH", str(target))
    monkeypatch.setattr(durable, "_WRITES", 0)
    monkeypatch.setattr(durable, "_ACKS", 0)
    monkeypatch.setattr(durable, "_FAILURES", 0)
    monkeypatch.setattr(durable, "_LAST_ERROR", None)
    monkeypatch.setattr(durable, "_LAST_WRITE_AT", None)

    assert durable.append_snapshot({"service": "worker"}, source="unit-test")

    records = durable.recent()
    status = durable.health()
    assert len(records) == 1
    assert records[0]["source"] == "unit-test"
    assert records[0]["snapshot"] == {"service": "worker"}
    assert status["state"] == "healthy"
    assert status["last_write_at"] == records[0]["recorded_at"]
