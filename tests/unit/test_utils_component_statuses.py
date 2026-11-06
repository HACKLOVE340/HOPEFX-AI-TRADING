# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tests for the package-level component status summary."""

from types import SimpleNamespace

from utils import get_all_component_statuses


def test_component_status_summary_without_app_has_empty_components():
    result = get_all_component_statuses()

    assert result["framework_version"]
    assert result["timestamp"]
    assert result["components"] == {}


def test_component_status_summary_collects_available_components():
    app = SimpleNamespace(
        brain=SimpleNamespace(get_health=lambda: {"state": "ready"}),
        broker=SimpleNamespace(connected=True),
        price_engine=SimpleNamespace(get_status=lambda: {"state": "ready"}),
    )

    result = get_all_component_statuses(app)

    assert result["components"] == {
        "brain": {"state": "ready"},
        "broker": {"connected": True},
        "price_engine": {"state": "ready"},
    }
