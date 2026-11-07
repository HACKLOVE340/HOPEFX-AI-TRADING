# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The runner preflight, and the runbook table it must agree with.

F95 stays open until a machine registers. What engineering can do is make the
machine choice measurable before it is made: a too-small box registers fine, picks
the job up, and fails ninety minutes later in a way that reads like flaky tests.
The preflight refuses it up front.

The interesting assertion here is the boring one: **the minimums are read back
from the runbook's table.** A preflight with its own copy of "4 vCPU" and a runbook
that says 8 is a control that quietly disagrees with its documentation, and the
operator reads the runbook.
"""

from __future__ import annotations

import importlib.util
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNBOOK = ROOT / "docs" / "runbooks" / "ci-self-hosted-runner.md"


def _preflight():
    name = "runner_preflight_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "ci" / "runner_preflight.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def preflight():
    return _preflight()


def _machine(**overrides):
    base = {
        "platform": "linux",
        "arch": "x86_64",
        "cpu": 8,
        "ram_gb": 16.0,
        "disk_gb": 200.0,
        "python": [3, 11],
        "git": "/usr/bin/git",
        "node": "/usr/bin/node",
        "npm": "/usr/bin/npm",
        "venv": True,
        "data": True,
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------------------
# The numbers come from the runbook
# --------------------------------------------------------------------------


def test_the_cpu_minimum_matches_the_runbooks_table(preflight):
    text = RUNBOOK.read_text(encoding="utf-8")
    stated = int(re.search(r"\|\s*CPU\s*\|\s*(\d+)\s*vCPU", text).group(1))

    assert preflight.MIN_CPU == stated


def test_the_ram_minimum_matches_the_runbooks_table(preflight):
    text = RUNBOOK.read_text(encoding="utf-8")
    stated = int(re.search(r"\|\s*RAM\s*\|\s*(\d+)\s*GB", text).group(1))

    assert preflight.MIN_RAM_GB == stated


def test_the_disk_minimum_matches_the_runbooks_table(preflight):
    text = RUNBOOK.read_text(encoding="utf-8")
    stated = int(re.search(r"\|\s*disk\s*\|\s*(\d+)\s*GB", text).group(1))

    assert preflight.MIN_DISK_GB == stated


def test_the_labels_match_the_workflow(preflight):
    """A runner registered without `hopefx` never picks the job up."""
    workflow = (ROOT / ".github" / "workflows" / "gates-self-hosted.yml").read_text(encoding="utf-8")

    assert "runs-on: [self-hosted, linux, x64, hopefx]" in workflow
    assert preflight.LABELS == "self-hosted,linux,x64,hopefx"
    # The runbook must install exactly those labels, or the operator follows it and
    # the job still queues.
    assert preflight.LABELS in RUNBOOK.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# The checks can fail
# --------------------------------------------------------------------------


def test_a_good_machine_passes(preflight):
    report = preflight.check(_machine())

    assert report.ok, [c for c in report.checks if not c[1]]


@pytest.mark.parametrize(
    ("field_name", "value", "named"),
    [
        ("cpu", 2, "cpu"),
        ("ram_gb", 3.0, "ram"),
        ("disk_gb", 10.0, "disk"),
        ("arch", "aarch64", "platform"),
        ("python", [3, 9], "python"),
        ("git", None, "git"),
    ],
)
def test_each_shortfall_fails_and_names_itself(preflight, field_name, value, named):
    report = preflight.check(_machine(**{field_name: value}))

    assert not report.ok
    failing = [name for name, ok, _detail in report.checks if not ok]
    assert named in failing


def test_the_detail_says_what_the_number_should_be(preflight):
    report = preflight.check(_machine(cpu=2))

    detail = next(d for n, ok, d in report.checks if n == "cpu" and not ok)
    assert "minimum 4" in detail
    assert "2 vCPU" in detail


def test_a_warm_venv_and_missing_data_are_reported_but_not_fatal(preflight):
    """Both change what a run costs, neither makes the machine unsuitable."""
    report = preflight.check(_machine(venv=False, data=False))

    assert report.ok
    detail = {name: d for name, _ok, d in report.checks}
    assert "will build one" in detail["venv"]
    assert "will skip" in detail["training data"]


def test_the_config_command_carries_the_labels(preflight):
    command = preflight.config_command()

    assert "--labels self-hosted,linux,x64,hopefx" in command
    assert "--unattended" in command
    assert "<registration token" in command, "the runbook must not ask for a token to be pasted into the repo"


def test_the_exit_code_reflects_the_verdict(preflight, monkeypatch):
    monkeypatch.setattr(preflight, "check", lambda *a, **k: preflight.Report())
    assert preflight.main(["--json"]) == 0

    bad = preflight.Report()
    bad.add("cpu", False, "2 vCPU (minimum 4)")
    monkeypatch.setattr(preflight, "check", lambda *a, **k: bad)
    assert preflight.main(["--json"]) == 1


def test_the_json_report_is_machine_readable(preflight):
    payload = preflight.check(_machine(cpu=1)).as_dict()

    assert payload["ok"] is False
    assert any(c["name"] == "cpu" and not c["ok"] for c in payload["checks"])
