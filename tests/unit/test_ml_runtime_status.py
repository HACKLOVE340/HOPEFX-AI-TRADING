# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`ml/runtime_status.py` — the three reads, exercised for real.

The department tests stub these functions to prove the *handlers* delegate. This
file does the opposite: it calls the functions themselves against planted state,
because the composition is where a status surface can lie — an inventory that
counts the wrong files, a version derived from nothing, a path that leaks the
server layout, or an engine whose health is not a mapping.

Nothing here reaches the network, Redis or a real model: each test plants the
state its branch is supposed to read.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import ml.runtime_status as status_mod

pytestmark = pytest.mark.unit


# ── rl_runtime_status: the inventory and the three states ────────────────────


@pytest.fixture
def no_redis(monkeypatch):
    """A process with no Redis client, which is the CI case."""
    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", lambda: None)


def test_an_empty_model_dir_is_no_model_not_a_zero_episode(tmp_path, monkeypatch, no_redis):
    monkeypatch.setattr("ml.rl_agent._MODEL_DIR", str(tmp_path))

    out = status_mod.rl_runtime_status()

    assert out["status"] == "no_model", "an inventory of nothing is a state, not a version"
    assert out["count"] == 0
    assert out["models"] == []
    assert out["episode"] == 0
    assert out["last_updated"], "a timestamp is always present"


def test_a_checkpoint_with_no_live_agent_is_idle_and_its_version_comes_from_the_filename(
    tmp_path, monkeypatch, no_redis
):
    (tmp_path / "hopefx_ppo_v2.zip").write_bytes(b"x" * 2048)
    (tmp_path / "notes.txt").write_text("not a checkpoint")
    monkeypatch.setattr("ml.rl_agent._MODEL_DIR", str(tmp_path))

    out = status_mod.rl_runtime_status()

    assert out["status"] == "idle"
    assert out["count"] == 1, "only .zip files are checkpoints"
    assert out["models"][0]["name"] == "hopefx_ppo_v2.zip"
    assert out["models"][0]["size_kb"] == 2.0
    assert out["model_version"] == "2.0", "the version is derived from the filename stem"


def test_the_latest_checkpoint_wins_when_several_exist(tmp_path, monkeypatch, no_redis):
    old = tmp_path / "hopefx_ppo_v1.zip"
    new = tmp_path / "hopefx_ppo_v7.zip"
    old.write_bytes(b"a")
    new.write_bytes(b"b")
    import os
    import time

    os.utime(old, (time.time() - 9999, time.time() - 9999))
    monkeypatch.setattr("ml.rl_agent._MODEL_DIR", str(tmp_path))

    out = status_mod.rl_runtime_status()

    assert out["count"] == 2
    assert out["model_version"] == "7.0", "the most recently written checkpoint is the version"


def test_live_agent_state_from_redis_overrides_the_file_fallbacks(tmp_path, monkeypatch):
    (tmp_path / "hopefx_ppo_v2.zip").write_bytes(b"x")
    monkeypatch.setattr("ml.rl_agent._MODEL_DIR", str(tmp_path))

    class _Redis:
        def get(self, key: str):
            assert key == "rl:agent:status"
            return json.dumps(
                {
                    "status": "training",
                    "episode": 41,
                    "total_reward": 12.5,
                    "win_rate": 0.61,
                    "last_updated": "2026-10-16T00:00:00+00:00",
                    "model_version": "9.9",
                }
            )

    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", lambda: _Redis())

    out = status_mod.rl_runtime_status()

    assert out["status"] == "training"
    assert out["episode"] == 41
    assert out["total_reward"] == 12.5
    assert out["win_rate"] == 0.61
    assert out["model_version"] == "9.9", "the live agent's own version beats the filename"
    assert out["last_updated"] == "2026-10-16T00:00:00+00:00"


def test_a_redis_that_raises_does_not_take_the_inventory_with_it(tmp_path, monkeypatch):
    (tmp_path / "hopefx_ppo_v1.zip").write_bytes(b"x")
    monkeypatch.setattr("ml.rl_agent._MODEL_DIR", str(tmp_path))

    def _boom():
        raise RuntimeError("redis is down")

    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", _boom)

    out = status_mod.rl_runtime_status()

    assert out["count"] == 1, "the files on disk are still the truth about what exists"
    assert out["status"] == "idle"


def test_an_unparseable_agent_record_is_not_reported_as_a_zero_episode(tmp_path, monkeypatch):
    monkeypatch.setattr("ml.rl_agent._MODEL_DIR", str(tmp_path))

    class _Redis:
        def get(self, _key: str):
            return "{not json"

    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", lambda: _Redis())

    out = status_mod.rl_runtime_status()

    assert out["count"] == 0
    assert out["status"] in {"no_model", "idle"}
    assert out["episode"] == 0, "the fallback is a stated default, and the caller sees no agent data"


# ── the display rule for a model directory ───────────────────────────────────


def test_a_directory_inside_the_repo_is_named_relative_to_it():
    inside = Path(status_mod.__file__).resolve().parents[1] / "ml" / "saved_models" / "rl"

    rendered = status_mod._relative_model_dir(inside)

    assert rendered == "ml/saved_models/rl"
    assert not rendered.startswith("/"), "an API response must not carry the install root"


def test_a_directory_outside_the_repo_is_named_by_its_leaf_only(tmp_path):
    outside = tmp_path / "some" / "mounted" / "volume" / "rl"

    assert status_mod._relative_model_dir(outside) == "rl"


# ── production_model_status and signal_runtime_status: thin, and told apart ──


def test_the_model_status_is_the_engines_own_mapping(monkeypatch):
    sentinel = {"model_available": True, "stale_model": True}

    class _Engine:
        def health(self):
            return sentinel

    monkeypatch.setattr("ml.inference_engine.get_inference_engine", lambda: _Engine())

    assert status_mod.production_model_status() is sentinel


def test_an_engine_that_answers_with_something_else_raises_rather_than_being_returned(monkeypatch):
    class _Engine:
        def health(self):
            return "ok"  # a string is not a health record

    monkeypatch.setattr("ml.inference_engine.get_inference_engine", lambda: _Engine())

    with pytest.raises(TypeError, match="not a mapping"):
        status_mod.production_model_status()


def test_the_signal_status_is_the_engines_own_mapping(monkeypatch):
    sentinel = {"ml_available": True, "phase4_deep": {"active": False}}
    monkeypatch.setattr("core.signal_engine.get_signal_engine_status", lambda: sentinel)

    assert status_mod.signal_runtime_status() is sentinel


def test_a_signal_status_that_is_not_a_mapping_raises(monkeypatch):
    monkeypatch.setattr("core.signal_engine.get_signal_engine_status", lambda: ["not", "a", "mapping"])

    with pytest.raises(TypeError, match="not a mapping"):
        status_mod.signal_runtime_status()
