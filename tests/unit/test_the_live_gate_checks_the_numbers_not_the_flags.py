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


# ---------------------------------------------------------------------------
# Checks 6 and 8 — a verdict that is not a boolean is not an approval
# ---------------------------------------------------------------------------
#
# Measured 2026-11-14, two more instances of the same class of defect in the same
# gate, found by exercising the checks the first pass did not reach.
#
# `_check_venue_evidence` returned whatever `core.venue_evidence.
# check_oanda_practice_evidence()` returned, with no validation. `check()` decides
# with `if not passed:`, so a helper answering `("false", "no evidence")` —
# a truthy non-empty STRING — OPENED the gate while recording
# `passed: 'false'` and the message "no evidence". The verdict and the message
# disagreed and the gate believed the string.
#
# `_check_model_evidence` did `failures = verify(); if failures:` against a
# function contracted to return `list[str]`. `None`, `""` and `0` therefore all
# certified the model. A verifier that returns nothing at all is not one that
# found nothing.


def _gate_with_stubbed_checks(tmp_path, monkeypatch):
    import sys
    import types

    from core import live_trading_gate as gm

    monkeypatch.setattr(gm, "ROOT", tmp_path)
    g = gm.LiveTradingGate()
    for name in [n for n in dir(g) if n.startswith("_check_")]:
        setattr(g, name, lambda _n=name: (True, f"stubbed pass: {_n}"))
    return g, gm, sys, types


@pytest.mark.parametrize(
    "verdict",
    [
        ("false", "no evidence"),
        ("no", "blocked"),
        (1, "ok"),
        (None, "unknown"),
        ("just a string",),
        None,
    ],
)
def test_the_venue_check_itself_refuses_a_non_boolean_verdict(tmp_path, monkeypatch, verdict):
    """The check must refuse at its OWN boundary, not rely on `check()` to catch it.

    This distinction is the whole test. Verified by mutation: with the check-level
    validation removed, `check()`'s own "non-bool is not a pass" net still blocks
    the gate — so asserting only `check().allowed is False` PASSED against the
    unfixed code, and the first version of this test was vacuous. Asserting the
    check's own return, and that its message names the offending VALUE, pins the
    layer that actually fixed the finding.
    """
    g, gm, sys, types = _gate_with_stubbed_checks(tmp_path, monkeypatch)
    fake = types.ModuleType("core.venue_evidence")
    fake.check_oanda_practice_evidence = lambda: verdict

    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setitem(sys.modules, "core.venue_evidence", fake)

    allowed, reason = gm.LiveTradingGate._check_venue_evidence(g)
    assert allowed is False, (
        f"the venue check accepted {verdict!r} as a verdict; it answered {allowed!r} / {reason!r}"
    )
    assert isinstance(allowed, bool)
    assert "not a boolean" in reason or "unreadable verdict" in reason, (
        f"refusal did not name the problem: {reason!r}"
    )


@pytest.mark.parametrize("verdict", [("false", "no evidence"), (None,), None])
def test_a_non_boolean_venue_verdict_cannot_open_the_gate(tmp_path, monkeypatch, verdict):
    """End to end, through the master check. Belt and braces on the same finding."""
    g, gm, sys, types = _gate_with_stubbed_checks(tmp_path, monkeypatch)
    fake = types.ModuleType("core.venue_evidence")
    fake.check_oanda_practice_evidence = lambda: verdict

    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setitem(sys.modules, "core.venue_evidence", fake)
    g._check_venue_evidence = gm.LiveTradingGate._check_venue_evidence.__get__(g)

    result = g.check()
    assert result.allowed is False, (
        f"a venue verdict of {verdict!r} opened the live-trading gate; the check recorded "
        f"{result.checks['venue_evidence']!r}"
    )
    assert isinstance(result.checks["venue_evidence"]["passed"], bool)


def test_a_genuine_true_venue_verdict_still_passes(tmp_path, monkeypatch):
    """The control, or refusing everything would satisfy the test above."""
    g, gm, sys, types = _gate_with_stubbed_checks(tmp_path, monkeypatch)
    fake = types.ModuleType("core.venue_evidence")
    fake.check_oanda_practice_evidence = lambda: (True, "practice evidence bound to adapter bytes")

    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setitem(sys.modules, "core.venue_evidence", fake)
    g._check_venue_evidence = gm.LiveTradingGate._check_venue_evidence.__get__(g)

    assert g.check().allowed is True


def test_a_genuine_false_venue_verdict_still_blocks(tmp_path, monkeypatch):
    g, gm, sys, types = _gate_with_stubbed_checks(tmp_path, monkeypatch)
    fake = types.ModuleType("core.venue_evidence")
    fake.check_oanda_practice_evidence = lambda: (False, "no practice evidence recorded")

    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setitem(sys.modules, "core.venue_evidence", fake)
    g._check_venue_evidence = gm.LiveTradingGate._check_venue_evidence.__get__(g)

    result = g.check()
    assert result.allowed is False
    assert "no practice evidence recorded" in result.reason


@pytest.mark.parametrize("returned", [None, "", 0, 1.5, {"failures": []}])
def test_a_verifier_that_returns_no_list_cannot_certify_the_model(monkeypatch, returned):
    """`verify()` is contracted to return `list[str]`; anything else is broken."""
    import sys
    import types

    fake = types.ModuleType("ml.verify_model")
    fake.verify = lambda: returned
    monkeypatch.setitem(sys.modules, "ml.verify_model", fake)

    allowed, reason = gate_module.LiveTradingGate()._check_model_evidence()
    assert allowed is False, f"verify() returning {returned!r} certified the model"
    assert "instead of a list" in reason


def test_a_clean_verifier_still_certifies(monkeypatch):
    """The control: `[]` means "checked, found nothing" and must still pass."""
    import sys
    import types

    fake = types.ModuleType("ml.verify_model")
    fake.verify = lambda: []
    monkeypatch.setitem(sys.modules, "ml.verify_model", fake)

    allowed, reason = gate_module.LiveTradingGate()._check_model_evidence()
    assert allowed is True, reason


def test_a_check_returning_a_non_bool_is_recorded_as_a_failure(tmp_path, monkeypatch):
    """`check()` is where the decision is made; a non-bool verdict is not a pass."""
    g, gm, sys, types = _gate_with_stubbed_checks(tmp_path, monkeypatch)
    g._check_kill_switch = lambda: ("false", "kill-switch is ACTIVE")

    result = g.check()
    assert result.allowed is False
    assert "instead of a boolean" in result.checks["kill_switch"]["message"]
    assert result.checks["kill_switch"]["passed"] is False


# ---------------------------------------------------------------------------
# Check 4 — the Sharpe gate's four resolution paths
# ---------------------------------------------------------------------------
#
# Third instance of the same class, found on the third pass. Every one of the
# Sharpe gate's four paths read its pass/fail flag with `bool(...)`, and
# `bool("false")` is **True**. Measured 2026-11-14: a report recording
# `gate_passed: "false"` — and `"no"` — CERTIFIED the gate on all four paths.
# A report that spells out a failure in a string was read as an approval.


def _sharpe_probe(tmp_path, monkeypatch, meta):
    import json

    from core import live_trading_gate as gm

    saved = tmp_path / "ml" / "saved_models"
    saved.mkdir(parents=True)
    (saved / "advanced_oos_meta.json").write_text(json.dumps(meta))
    monkeypatch.setattr(gm, "ROOT", tmp_path)
    return gm.LiveTradingGate()._check_sharpe_gate()


@pytest.mark.parametrize("flag", ["false", "no", "0", "False", "NO"])
def test_a_string_failure_flag_cannot_certify_the_primary_sharpe_gate(tmp_path, monkeypatch, flag):
    """Path 4: `bool("false")` is True, so a spelled-out failure passed."""
    allowed, reason = _sharpe_probe(
        tmp_path, monkeypatch, {"sharpe_gate": {"gate_passed": flag, "n_trades": 700, "se": 0.05}}
    )
    assert allowed is False, f"gate_passed={flag!r} certified the Sharpe gate: {reason!r}"


@pytest.mark.parametrize("flag", ["false", "no"])
def test_a_string_failure_flag_cannot_certify_the_authoritative_gate(tmp_path, monkeypatch, flag):
    """Path 2."""
    allowed, reason = _sharpe_probe(
        tmp_path,
        monkeypatch,
        {"sharpe_gate_authoritative": {"gate_passed": flag, "pooled_n_trades": 628, "pooled_sharpe_se": 0.05}},
    )
    assert allowed is False, f"gate_passed={flag!r} certified the authoritative gate: {reason!r}"


@pytest.mark.parametrize("flag", ["false", "no"])
def test_a_string_failure_flag_cannot_certify_the_extended_gate(tmp_path, monkeypatch, flag):
    """Path 3."""
    allowed, reason = _sharpe_probe(
        tmp_path,
        monkeypatch,
        {
            "multi_symbol_backtest_extended": {
                "sharpe_gate_passed": flag,
                "pooled_n_trades": 700,
                "pooled_sharpe_se": 0.05,
            }
        },
    )
    assert allowed is False, f"sharpe_gate_passed={flag!r} certified the extended gate: {reason!r}"


@pytest.mark.parametrize("flag", [None, "nonsense", 2, 1.5, []])
def test_an_unreadable_flag_is_refused_not_guessed(tmp_path, monkeypatch, flag):
    """A flag that is neither pass nor fail is not a pass."""
    allowed, reason = _sharpe_probe(
        tmp_path, monkeypatch, {"sharpe_gate": {"gate_passed": flag, "n_trades": 700, "se": 0.05}}
    )
    assert allowed is False, f"gate_passed={flag!r} was guessed into a pass"
    assert "not a boolean" in reason or "not be read" in reason


# Controls: the fix must not refuse flags that are genuinely readable.


@pytest.mark.parametrize("flag", [True, "true", "yes", 1])
def test_a_genuine_pass_flag_still_passes(tmp_path, monkeypatch, flag):
    allowed, reason = _sharpe_probe(
        tmp_path, monkeypatch, {"sharpe_gate": {"gate_passed": flag, "n_trades": 700, "se": 0.05}}
    )
    assert allowed is True, f"gate_passed={flag!r} was refused: {reason!r}"


@pytest.mark.parametrize("flag", [False, "false", "no", 0])
def test_a_genuine_fail_flag_still_blocks(tmp_path, monkeypatch, flag):
    allowed, _ = _sharpe_probe(
        tmp_path, monkeypatch, {"sharpe_gate": {"gate_passed": flag, "n_trades": 700, "se": 0.05}}
    )
    assert allowed is False


@pytest.mark.parametrize(
    ("n", "se"),
    [(100, 0.05), (700, 0.2), (700, -0.05), (700, float("nan"))],
)
def test_the_numeric_requirements_still_bite(tmp_path, monkeypatch, n, se):
    """A true flag cannot substitute for an inadequate sample or SE."""
    allowed, _ = _sharpe_probe(
        tmp_path, monkeypatch, {"sharpe_gate": {"gate_passed": True, "n_trades": n, "se": se}}
    )
    assert allowed is False
