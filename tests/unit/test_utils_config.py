# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Regression tests for the legacy environment-backed utility config."""

from utils.config import Config


def test_from_env_uses_production_when_profile_environment_is_empty(monkeypatch):
    monkeypatch.setenv("HOPEFX_PROFILE", "")

    assert Config.from_env().profile == "production"


def test_from_env_prefers_explicit_profile(monkeypatch):
    monkeypatch.setenv("HOPEFX_PROFILE", "staging")

    assert Config.from_env("test").profile == "test"
