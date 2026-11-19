# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A derivation from a model's own evaluation must never qualify it for live trading.

Found by trying to break the gate rather than by reading it. The committed
`trade_evidence.json` is a RECONSTRUCTION — the served model's out-of-sample
probabilities paired with next-bar returns, no order ever placed. Adding 0.0005
to every return took its Sharpe from 0.684 to 1.046 and `validate_trade_evidence`
returned **PASSED**.

Every existing check passed for a real reason: `net = raw - cost` still
reconciled, because shifting a constant preserves it. That is the point worth
holding onto — reconciliation proves a ledger is *self-consistent*, and a
fabrication can be perfectly self-consistent. Only the ledger's own declaration
of what it is can separate "we executed this" from "we computed this", and
nothing was reading it.

These tests hold that separation from both sides: a reconstruction cannot pass
however good its numbers, and a genuine realised ledger still can.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "ml" / "saved_models" / "trade_evidence.json"


@pytest.fixture(scope="module")
def reconstruction() -> dict:
    return json.loads(EVIDENCE.read_text())


def _shifted(ledger: dict, bump: float) -> dict:
    """Every return raised by *bump*, keeping reconciliation exact."""
    out = copy.deepcopy(ledger)
    for row in out["symbols"][0]["trades"]:
        row["raw_return"] = row["raw_return"] + bump
        row["net_return"] = row["raw_return"] - row["cost_return"]
    return out


def _shift_that_clears_the_gate(ledger: dict, factor: float = 10.0, target: float = 1.2) -> float:
    """The smallest uniform shift that takes this ledger's Sharpe above *target*.

    Computed rather than hardcoded. A fixed 0.0005 was tuned to one particular
    ledger and stopped clearing the bar the moment the ledger was rebuilt at the
    model's horizon — so the test began failing for a reason unrelated to what it
    asserts. Adding a constant to every return raises the mean by exactly that
    constant and leaves the dispersion unchanged, so the required shift is
    linear and has a closed form.
    """
    nets = [row["net_return"] for row in ledger["symbols"][0]["trades"]]
    n = len(nets)
    mean = sum(nets) / n
    var = sum((x - mean) ** 2 for x in nets) / (n - 1)
    std = var**0.5
    # (mean + d) / std * factor >= target  ->  d >= target * std / factor - mean
    return max(target * std / factor - mean, 0.0) + 1e-6


def test_a_reconstruction_that_clears_every_threshold_still_fails(tmp_path, reconstruction):
    """The exact construction that PASSED before this check existed."""
    from ml.verify_model import validate_trade_evidence

    ledger = _shifted(reconstruction, _shift_that_clears_the_gate(reconstruction))
    path = tmp_path / "shifted.json"
    path.write_text(json.dumps(ledger))

    passed, reason, _metrics = validate_trade_evidence(path, ledger["model_sha256"])
    assert passed is False, "a reconstruction qualified a model for live trading"
    assert "not a record of realised trades" in reason

    # And prove the numbers really would have cleared the bar, so this test is
    # about the KIND check and not about the arithmetic failing first. The kind
    # is the only difference between this file and the one in the next test,
    # which passes.
    _ok, _why, integrity = validate_trade_evidence(
        path, ledger["model_sha256"], require_realized=False
    )
    assert integrity["sharpe"] >= 1.0, integrity
    assert integrity["sharpe_se"] <= 0.10, integrity
    assert integrity["n_trades"] >= 600, integrity


def test_the_committed_reconstruction_is_refused_for_qualification(reconstruction):
    from ml.verify_model import validate_trade_evidence

    passed, reason, _ = validate_trade_evidence(EVIDENCE, reconstruction["model_sha256"])
    assert passed is False
    assert "reconstructed_from_oos_probabilities" in reason


def test_but_its_integrity_can_still_be_checked(reconstruction):
    """`require_realized=False` is for audits and drift, never for qualification.

    Without this the reconstruction could not justify lowering a registry claim,
    and the honest way to correct a number would be closed off again.
    """
    from ml.verify_model import validate_trade_evidence

    _passed, _reason, metrics = validate_trade_evidence(
        EVIDENCE, reconstruction["model_sha256"], require_realized=False
    )
    assert metrics["n_trades"] == reconstruction["summary"]["n_trades"]
    assert "sharpe" in metrics


def test_an_unlabelled_ledger_is_refused(tmp_path, reconstruction):
    """Absence is not permission; the default must not be the permissive one."""
    from ml.verify_model import validate_trade_evidence

    ledger = copy.deepcopy(reconstruction)
    ledger.pop("evidence_kind")
    path = tmp_path / "unlabelled.json"
    path.write_text(json.dumps(ledger))

    passed, reason, _ = validate_trade_evidence(path, ledger["model_sha256"])
    assert passed is False
    assert "declares no evidence_kind" in reason


def test_a_genuine_realized_ledger_is_still_accepted(tmp_path, reconstruction):
    """The rule must let real evidence through, or it is a blanket refusal.

    Takes the committed reconstruction, relabels it as realised, and shifts it
    clear of the gate: the point is that ONLY the label changes and the verdict
    changes with it.
    """
    from ml.verify_model import validate_trade_evidence

    ledger = _shifted(reconstruction, _shift_that_clears_the_gate(reconstruction))
    ledger["evidence_kind"] = "realized_paper_trades"
    # F268: a kind label is not enough any more. The gate also asks whose fills
    # these were, and refuses a ledger that will not say. This test is about the
    # KIND check admitting a genuinely realised ledger, so it supplies the plane
    # a real one would carry — the paper broker's, which is the honest one for a
    # ledger that claims paper executions.
    ledger["evidence_plane"] = "paper_broker"
    path = tmp_path / "realized.json"
    path.write_text(json.dumps(ledger))

    passed, reason, metrics = validate_trade_evidence(path, ledger["model_sha256"])
    assert passed is True, reason
    assert metrics["sharpe"] >= 1.0


def test_a_relabelled_ledger_with_no_plane_is_refused(tmp_path, reconstruction):
    """The upgrade this finding blocks: kind says realised, provenance says nothing.

    Before F268 the gate read only `evidence_kind`. A reconstruction relabelled
    `realized_paper_trades` and shifted clear of the thresholds was ACCEPTED — the
    previous test did exactly that and asserted `passed is True`. Now the same
    ledger without an `evidence_plane` is refused, so the label alone cannot
    promote evidence.
    """
    from ml.verify_model import validate_trade_evidence

    ledger = _shifted(reconstruction, _shift_that_clears_the_gate(reconstruction))
    ledger["evidence_kind"] = "realized_paper_trades"
    ledger.pop("evidence_plane", None)
    path = tmp_path / "no-plane.json"
    path.write_text(json.dumps(ledger))

    passed, reason, _ = validate_trade_evidence(path, ledger["model_sha256"])
    assert passed is False
    assert "evidence_plane" in reason


def test_the_permitted_kinds_are_an_explicit_allowlist():
    """A denylist would silently admit the next kind someone invents."""
    from ml.verify_model import REALIZED_EVIDENCE_KINDS

    assert isinstance(REALIZED_EVIDENCE_KINDS, frozenset)
    assert "reconstructed_from_oos_probabilities" not in REALIZED_EVIDENCE_KINDS
    assert REALIZED_EVIDENCE_KINDS, "an empty allowlist refuses every ledger, including real ones"
