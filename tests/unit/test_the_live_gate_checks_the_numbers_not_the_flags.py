"""The gate before real capital must validate measurements, not trust flags.

`core/live_trading_gate.py` is the single authoritative check before any live
order. Its docstring promises that "all checks degrade gracefully — if a
component is unavailable the gate defaults to BLOCKED (fail-safe)". It does fail
closed when a component is *missing*. It did not fail closed when a component
answered with impossible numbers, which is the harder case: the data structure
exists, the read succeeds, and the values are not measurements of anything.

Measured 2026-11-14, on the committed tree, before these checks existed.

`_check_oos_accuracy`, given a metadata file containing:

    {"oos_accuracy": 0.65, "oos_p_value": 0.01, "oos_n": 0}

answered **"gate passed"**. So did `oos_n: -100`, a file with `oos_n` omitted
entirely, `oos_accuracy: 1.5` and `oos_p_value: -3.0`. The sample size was read
but never compared to anything, so zero observations satisfied a statistical
claim; and an accuracy above 1.0 and a p-value below 0.0 were accepted as
readings. A p-value with no sample behind it is not evidence of significance,
and the gate exists precisely to refuse that kind of assertion.

`_check_paper_clock` had the same shape. It read `complete` from the clock and
returned the 30-day requirement met without ever comparing `elapsed_days` to 30.
A clock reporting `complete: True` passed with `elapsed_days` of **0.0**, of
**3.0**, and of **-5.0**. The 30-day paper requirement — the one requirement the
external review says no amount of replay can satisfy — was decorative, and a
negative elapsed time was accepted as a completed run.

The pattern in both: a boolean the module trusts, standing in front of a number
it can check. These tests pin the numbers.

`--id LIVE-GATE-TRUSTS-FLAGS`
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import live_trading_gate as gate_module


@pytest.fixture()
def gate(tmp_path, monkeypatch):
    """A gate whose ROOT is a temp dir, so nothing reads the real artifacts."""
    monkeypatch.setattr(gate_module, "ROOT", tmp_path)
    return gate_module.LiveTradingGate()


def _write_oos(root: Path, payload: dict) -> None:
    (root / "advanced_oos_meta.json").write_text(json.dumps(payload))


# ---------------------------------------------------------------------------
# Check 3 — OOS accuracy must be a measurement
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("n", [0, 1, 5, -100])
def test_an_unsupportable_sample_size_blocks(gate, tmp_path, n):
    """A p-value and an accuracy cannot be significant on no observations."""
    _write_oos(tmp_path, {"oos_accuracy": 0.65, "oos_p_value": 0.01, "oos_n": n})
    allowed, reason = gate._check_oos_accuracy()
    assert not allowed, f"oos_n={n} was accepted as evidence; reason was {reason!r}"
    assert "sample size" in reason


def test_metadata_with_no_sample_size_at_all_blocks(gate, tmp_path):
    """The strongest version of the defect: `oos_n` simply absent.

    `int(oos.get("oos_n", oos.get("oos_size", 0)))` produced 0 for a missing key,
    and 0 was never compared to anything — so the absence of any sample size was
    indistinguishable from a passing measurement.
    """
    _write_oos(tmp_path, {"oos_accuracy": 0.65, "oos_p_value": 0.01})
    allowed, reason = gate._check_oos_accuracy()
    assert not allowed
    assert "no sample size" in reason


@pytest.mark.parametrize(
    "payload",
    [
        {"oos_accuracy": 1.5, "oos_p_value": 0.01, "oos_n": 500},
        {"oos_accuracy": -0.2, "oos_p_value": 0.01, "oos_n": 500},
        {"oos_accuracy": 0.65, "oos_p_value": -3.0, "oos_n": 500},
        {"oos_accuracy": 0.65, "oos_p_value": 1.7, "oos_n": 500},
    ],
)
def test_values_outside_their_own_range_block(gate, tmp_path, payload):
    """An accuracy of 1.5 and a p-value of -3 are not readings of anything."""
    _write_oos(tmp_path, payload)
    allowed, reason = gate._check_oos_accuracy()
    assert not allowed, f"{payload} was accepted: {reason!r}"


def test_a_genuine_measurement_still_passes(gate, tmp_path):
    """The control. Without this, every check above could be satisfied by
    blocking everything, which would be a gate nobody could ever open."""
    _write_oos(tmp_path, {"oos_accuracy": 0.65, "oos_p_value": 0.01, "oos_n": 679})
    allowed, reason = gate._check_oos_accuracy()
    assert allowed, reason
    assert "n=679" in reason


def test_a_real_but_insufficient_accuracy_still_blocks(gate, tmp_path):
    """The original purpose of the check must survive the new ones."""
    _write_oos(tmp_path, {"oos_accuracy": 0.55, "oos_p_value": 0.01, "oos_n": 679})
    allowed, reason = gate._check_oos_accuracy()
    assert not allowed
    assert "threshold" in reason


# ---------------------------------------------------------------------------
# Check 2 — the 30-day paper clock must be 30 days
# ---------------------------------------------------------------------------


class _FakeClock:
    def __init__(self, status: dict) -> None:
        self._status = status

    def status(self) -> dict:
        return self._status


@pytest.mark.parametrize("elapsed", [0.0, 0.5, 3.0, 29.9, -5.0])
def test_a_complete_flag_cannot_replace_elapsed_time(gate, monkeypatch, elapsed):
    """The requirement is a number; it is enforced against the number reported.

    Measured: 0.0, 3.0 and -5.0 all passed because only the flag was read.
    """
    monkeypatch.setattr(gate_module, "get_clock", lambda: _FakeClock({"complete": True, "elapsed_days": elapsed}))
    allowed, reason = gate._check_paper_clock()
    assert not allowed, f"elapsed_days={elapsed} with complete=True was accepted: {reason!r}"


def test_a_non_finite_elapsed_time_blocks(gate, monkeypatch):
    monkeypatch.setattr(
        gate_module, "get_clock", lambda: _FakeClock({"complete": True, "elapsed_days": float("inf")})
    )
    allowed, reason = gate._check_paper_clock()
    assert not allowed
    assert "non-finite" in reason


def test_a_genuinely_complete_clock_still_passes(gate, monkeypatch):
    """The control for the paper clock."""
    monkeypatch.setattr(gate_module, "get_clock", lambda: _FakeClock({"complete": True, "elapsed_days": 30.0}))
    allowed, reason = gate._check_paper_clock()
    assert allowed, reason


def test_an_incomplete_clock_is_still_blocked(gate, monkeypatch):
    """The original purpose survives: a clock that has not finished must block."""
    monkeypatch.setattr(
        gate_module,
        "get_clock",
        lambda: _FakeClock({"complete": False, "elapsed_days": 10.0, "remaining_days": 20.0}),
    )
    allowed, reason = gate._check_paper_clock()
    assert not allowed
    assert "remaining" in reason


def test_an_unmeasured_clock_is_still_refused(gate, monkeypatch):
    """`unmeasured` must keep working; it is the clock's own honest refusal."""
    monkeypatch.setattr(
        gate_module,
        "get_clock",
        lambda: _FakeClock({"unmeasured": True, "refusal_reason": "no practice account linked"}),
    )
    allowed, reason = gate._check_paper_clock()
    assert not allowed
    assert "no practice account linked" in reason


# ---------------------------------------------------------------------------
# The shape of the defect, stated once
# ---------------------------------------------------------------------------


def test_every_gate_check_returns_a_pair_and_never_raises(gate):
    """Both fixes must preserve the module's contract: measure, do not raise.

    A check that raises inside `check()` would take down the caller rather than
    reporting a refusal, and the docstring promises the opposite.
    """
    for name in dir(gate):
        if not name.startswith("_check_"):
            continue
        allowed, reason = getattr(gate, name)()
        assert isinstance(allowed, bool), f"{name} returned {type(allowed)}"
        assert isinstance(reason, str) and reason, f"{name} returned an empty reason"
