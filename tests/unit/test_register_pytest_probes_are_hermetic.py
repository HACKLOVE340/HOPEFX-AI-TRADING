# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The correction register's pytest-backed probes give the same answer on every machine.

Measured 2026-11-26: `PAPER-CLOSE-TEST-ORDER-MISMATCH` read OPEN on a machine
with a Redis on localhost:6379 and FIXED on one without, so
`correction_register.py --check` reported OPEN 15 or OPEN 14 for one tree
depending on where it ran. The test it ran passes on the paper broker's
in-memory path and fails on the Redis-backed one (positions come back from an
unordered Redis set). The probe started that test with the caller's
environment, so it measured the machine.

A second defect sat beside it: the parser counted only `FAILED` lines, so a
node that ERRORed, was skipped or was never collected read as "passes".

`subprocess.run` is replaced here, so these tests start no pytest and touch no
Redis.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "correction_register.py"


def _register():
    name = "_cr_hermetic_under_test"
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _fake_run(stdout: str, returncode: int, seen: list):
    def run(cmd, *args, **kwargs):
        seen.append(kwargs)
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")

    return run


def _cache(cr) -> dict:
    # Pre-fix the cache was `_PYTEST_FAILURES`; post-fix `_PYTEST_OUTCOMES`. Clear whichever exists.
    for name in ("_PYTEST_OUTCOMES", "_PYTEST_FAILURES"):
        cache = getattr(cr, name, None)
        if isinstance(cache, dict):
            cache.clear()
    return {}


def _paper_finding(cr):
    return next(f for f in cr.FINDINGS if f.id == "PAPER-CLOSE-TEST-ORDER-MISMATCH")


def _mt_finding(cr):
    return next(f for f in cr.FINDINGS if f.id == "MULTIPLE-TESTING-TEST-KEYERROR-MODELS")


def test_the_pytest_subprocess_cannot_reach_the_machines_redis(monkeypatch):
    cr = _register()
    _cache(cr)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    seen: list = []
    nodes = cr._TIP_UNIT_FAILURES
    out = f"FAILED {nodes[0]} - KeyError\nFAILED {nodes[1]} - AssertionError\n"
    monkeypatch.setattr(cr.subprocess, "run", _fake_run(out, 1, seen))
    _mt_finding(cr).measure()
    assert seen, "the probe started no pytest; this test would be vacuous"
    env = seen[0].get("env")
    assert env is not None, "the probe inherited the caller's environment, Redis included"
    assert env["REDIS_URL"] != "redis://localhost:6379/0"
    assert env["REDIS_URL"].startswith("redis://127.0.0.1:1/")


@pytest.mark.parametrize("ambient", ["redis://localhost:6379/0", None])
def test_the_paper_close_answer_does_not_depend_on_ambient_redis(monkeypatch, ambient):
    """Same answer with and without a Redis on the machine.

    The paper broker now restores positions from Redis in recorded open-time
    order (`brokers/paper_trading.py::_open_order_key`), so the close order no
    longer depends on the backend and the probe reads FIXED on every machine.
    """
    cr = _register()
    _cache(cr)
    if ambient:
        monkeypatch.setenv("REDIS_URL", ambient)
    else:
        monkeypatch.delenv("REDIS_URL", raising=False)
    nodes = cr._TIP_UNIT_FAILURES
    out = f"FAILED {nodes[0]} - KeyError\nPASSED {nodes[1]}\n"
    monkeypatch.setattr(cr.subprocess, "run", _fake_run(out, 1, []))
    status, evidence = _paper_finding(cr).measure()
    assert status == cr.FIXED, evidence
    assert "no longer depends on the backend" in evidence


def test_the_paper_close_probe_still_reads_open_without_the_ordered_restore(monkeypatch):
    """Remove the open-time restore and the Redis-backed half is OPEN again."""
    cr = _register()
    _cache(cr)
    monkeypatch.delenv("REDIS_URL", raising=False)
    real_code = cr._code

    def code(rel):
        text = real_code(rel)
        if rel == "brokers/paper_trading.py":
            text = text.replace('sorted(state.get("positions", []), key=_open_order_key)', 'state.get("positions", [])')
        return text

    monkeypatch.setattr(cr, "_code", code)
    nodes = cr._TIP_UNIT_FAILURES
    out = f"FAILED {nodes[0]} - KeyError\nPASSED {nodes[1]}\n"
    monkeypatch.setattr(cr.subprocess, "run", _fake_run(out, 1, []))
    status, evidence = _paper_finding(cr).measure()
    assert status == cr.OPEN, evidence
    assert "smembers" in evidence


@pytest.mark.parametrize(
    "line",
    [
        "ERROR {node} - fixture 'x' not found",
        "SKIPPED [1] {node}: no data",
        "",  # never collected: no line at all
    ],
)
def test_a_node_that_did_not_pass_is_never_reported_fixed(monkeypatch, line):
    cr = _register()
    _cache(cr)
    nodes = cr._TIP_UNIT_FAILURES
    out = f"FAILED {nodes[1]} - AssertionError\n" + line.format(node=nodes[0]) + "\n"
    monkeypatch.setattr(cr.subprocess, "run", _fake_run(out, 1, []))
    status, evidence = _mt_finding(cr).measure()
    assert status != cr.FIXED, evidence
    if line.startswith("ERROR"):
        assert status == cr.OPEN, evidence
    else:
        assert status == cr.UNVERIFIED, evidence


def test_positive_evidence_still_closes_and_a_failure_still_opens(monkeypatch):
    cr = _register()
    nodes = cr._TIP_UNIT_FAILURES
    _cache(cr)
    monkeypatch.setattr(cr.subprocess, "run", _fake_run(f"PASSED {nodes[0]}\nPASSED {nodes[1]}\n", 0, []))
    assert _mt_finding(cr).measure()[0] == cr.FIXED
    _cache(cr)
    monkeypatch.setattr(cr.subprocess, "run", _fake_run(f"FAILED {nodes[0]} - x\nPASSED {nodes[1]}\n", 1, []))
    assert _mt_finding(cr).measure()[0] == cr.OPEN


def test_a_paper_close_failure_on_the_in_memory_path_is_open(monkeypatch):
    cr = _register()
    _cache(cr)
    nodes = cr._TIP_UNIT_FAILURES
    monkeypatch.setattr(cr.subprocess, "run", _fake_run(f"PASSED {nodes[0]}\nFAILED {nodes[1]} - x\n", 1, []))
    assert _paper_finding(cr).measure()[0] == cr.OPEN
