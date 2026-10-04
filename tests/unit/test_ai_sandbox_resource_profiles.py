# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Heavy sandbox work receives an explicit bounded resource profile."""

from __future__ import annotations

import subprocess

import pytest

from ai.sandbox import runner


def _capture(monkeypatch):
    captured = {}

    def run(argv, **kwargs):
        captured.update(kwargs)
        captured["argv"] = argv
        return subprocess.CompletedProcess(argv, 0, "done", "")

    monkeypatch.setattr(runner.subprocess, "run", run)
    return captured


def test_heavy_profile_allows_larger_jobs_within_the_existing_ceiling(monkeypatch):
    captured = _capture(monkeypatch)
    result = runner.run("print('done')", profile="heavy", prefilter=False)
    assert result.ok
    assert captured["timeout"] == 180.0
    assert captured["preexec_fn"].args == (120, 2 * 1024**3)
    assert captured["argv"][1:3] == ["-I", "-B"]
    assert "shell" not in captured


def test_default_profile_retains_existing_limits(monkeypatch):
    captured = _capture(monkeypatch)
    runner.run("print('done')", prefilter=False)
    assert captured["timeout"] == 10.0
    assert captured["preexec_fn"].args == (5, 512 * 1024**2)


def test_heavy_profile_honors_smaller_explicit_limits(monkeypatch):
    captured = _capture(monkeypatch)
    runner.run(
        "print('done')",
        profile="heavy",
        timeout_s=20,
        cpu_seconds=8,
        address_space_bytes=1024**3,
        prefilter=False,
    )
    assert captured["timeout"] == 20
    assert captured["preexec_fn"].args == (8, 1024**3)


def test_heavy_profile_prevents_numerical_thread_oversubscription(monkeypatch):
    captured = _capture(monkeypatch)
    monkeypatch.setenv("SECURITY_JWT_SECRET", "do-not-inherit")
    runner.run(
        "print('done')",
        profile="heavy",
        prefilter=False,
        extra_env={"OPENBLAS_NUM_THREADS": "200"},
    )
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        assert captured["env"][name] == "1"
    assert "SECURITY_JWT_SECRET" not in captured["env"]


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_invalid_time_limit_refuses_before_process_creation(monkeypatch, timeout):
    captured = _capture(monkeypatch)
    result = runner.run("print('done')", timeout_s=timeout, prefilter=False)
    assert not result.ok
    assert result.reason_codes == ("invalid_resource_limits",)
    assert captured == {}


def test_unknown_profile_is_refused_without_running_code(monkeypatch):
    captured = _capture(monkeypatch)
    result = runner.run("print('done')", profile="unlimited", prefilter=False)
    assert not result.ok
    assert result.reason_codes == ("unknown_resource_profile",)
    assert captured == {}


def test_real_heavy_process_can_allocate_more_than_the_standard_memory_budget():
    code = "buffer = bytearray(600 * 1024 * 1024); print(len(buffer))"
    standard = runner.run(code)
    assert not standard.ok
    assert "MemoryError" in standard.stderr
    heavy = runner.run(code, profile="heavy")
    assert heavy.ok, heavy.stderr
    assert str(600 * 1024 * 1024) in heavy.stdout
