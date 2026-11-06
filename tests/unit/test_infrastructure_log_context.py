# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tests for structured log context serialization."""

from infrastructure.logging import LogContext


def test_log_context_serializes_none_extra_as_empty_mapping():
    context = LogContext(component="worker")

    assert context.to_dict()["component"] == "worker"
    assert "extra" not in context.to_dict()


def test_log_context_preserves_extra_fields():
    context = LogContext(component="worker", extra={"job_id": "job-1"})

    assert context.to_dict()["job_id"] == "job-1"
