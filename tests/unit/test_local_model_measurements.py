"""The machine measurements and the external effects of `ai.local_model`.

These decide which model tier may start and whether the runtime can be
launched at all, so each failure must read as a measured "no", never as an
exception or an invented capacity.
"""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from ai import local_model


def test_ram_falls_back_to_sysconf_when_meminfo_is_unreadable(monkeypatch):
    def no_meminfo(*_a, **_k):
        raise OSError("no /proc here")

    monkeypatch.setattr("builtins.open", no_meminfo)
    monkeypatch.setattr(local_model.os, "sysconf", lambda name: 4096 if name == "SC_PAGE_SIZE" else 262144)
    assert local_model.total_ram_gib() == pytest.approx(1.0)


def test_ram_that_cannot_be_measured_is_zero(monkeypatch):
    def no_meminfo(*_a, **_k):
        raise OSError("no /proc here")

    def no_sysconf(_name):
        raise ValueError("unsupported")

    monkeypatch.setattr("builtins.open", no_meminfo)
    monkeypatch.setattr(local_model.os, "sysconf", no_sysconf)
    assert local_model.total_ram_gib() == 0.0


def test_vram_is_summed_from_nvidia_smi(monkeypatch):
    monkeypatch.setattr(local_model.shutil, "which", lambda _b: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(
        local_model.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="8192\n8192\nN/A\n", returncode=0)
    )
    assert local_model.total_vram_gib() == pytest.approx(16.0)


def test_vram_without_gpu_tooling_or_with_a_failing_tool_is_zero(monkeypatch):
    monkeypatch.setattr(local_model.shutil, "which", lambda _b: None)
    assert local_model.total_vram_gib() == 0.0

    def fails(*_a, **_k):
        raise subprocess.SubprocessError("driver gone")

    monkeypatch.setattr(local_model.shutil, "which", lambda _b: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(local_model.subprocess, "run", fails)
    assert local_model.total_vram_gib() == 0.0


def test_capacity_is_both_measurements(monkeypatch):
    monkeypatch.setattr(local_model, "total_ram_gib", lambda: 12.0)
    monkeypatch.setattr(local_model, "total_vram_gib", lambda: 0.0)
    assert local_model.measure_capacity() == (12.0, 0.0)


def test_launch_and_pull_refuse_without_ollama(monkeypatch):
    monkeypatch.setattr(local_model.shutil, "which", lambda _b: None)
    with pytest.raises(OSError, match="not installed"):
        local_model._default_launch()
    with pytest.raises(OSError, match="not installed"):
        local_model._default_pull("llama3.2:3b")


def test_a_failed_pull_says_which_model_and_why(monkeypatch):
    monkeypatch.setattr(local_model.shutil, "which", lambda _b: "/usr/bin/ollama")
    monkeypatch.setattr(
        local_model.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=1, stderr="pull model manifest: file does not exist"),
    )
    with pytest.raises(RuntimeError, match=r"ollama pull nope exited 1: pull model manifest"):
        local_model._default_pull("nope")
