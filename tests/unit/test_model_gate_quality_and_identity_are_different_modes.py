# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`--ci-quarantine` validates IDENTITY for paper builds. It is not a quality pass.

That is the function's own contract, and it was not the behaviour: the Sharpe gate
was enforced in quarantine mode too. It went unnoticed only because the shipped
registry advertised `sharpe: 1.52`, `sharpe_gate_passed: true` from a window the
entry itself calls leakage-contaminated. Correcting that figure to the verified
0.6841 exposed the mismatch — paper CI began failing for a QUALITY reason while
presenting itself as a quarantine, and the tempting repair was to put the 1.52
back.

These tests pin the separation so neither half can drift into the other: identity
failures fail in both modes, quality failures fail only in the real gate.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
# Invoked as a MODULE, the way scripts/ci/gate_d_model_accuracy.py invokes it.
# Running the file path directly puts `ml/` on sys.path instead of the repo root,
# so `from ml.artifact_provenance import ...` fails before any check runs — a test
# harness that cannot start the subject proves nothing about it.
VERIFY_MODULE = "ml.verify_model"


def _quarantine() -> subprocess.CompletedProcess:
    return subprocess.run(  # nosec B603 — fixed argument list
        [sys.executable, "-m", VERIFY_MODULE, "--ci-quarantine"],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )


def _strict() -> subprocess.CompletedProcess:
    return subprocess.run(  # nosec B603 — fixed argument list
        [sys.executable, "-m", VERIFY_MODULE],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )


def test_the_shipped_tree_passes_quarantine():
    """Paper CI must be able to verify identity without certifying quality."""
    result = _quarantine()
    assert result.returncode == 0, f"quarantine failed:\n{result.stdout}{result.stderr}"
    assert "PAPER QUARANTINE" in result.stdout


def test_the_shipped_tree_fails_the_strict_gate_on_sharpe():
    """The real gate must refuse this model, and name the reason.

    If this ever starts passing, the model genuinely cleared 1.0 and the
    assertions below should be retired deliberately — not quietly satisfied.
    """
    result = _strict()
    assert result.returncode != 0, "the strict gate approved a model with Sharpe 0.684"
    # Read from the registry rather than pinned: the figure changed once already
    # (a horizon rebuild) and pinning it made a *correct* correction fail a test.
    entry = json.loads((ROOT / "ml" / "saved_models" / "registry.json").read_text())["versions"]["xgb_horizon5_v3"]
    assert f"Sharpe={entry['sharpe']:.4f} < required 1.0" in result.stderr


def test_quarantine_prints_the_corrected_sharpe_not_the_retired_one():
    """The 1.52 must not survive anywhere a reader would see it as current."""
    entry = json.loads((ROOT / "ml" / "saved_models" / "registry.json").read_text())["versions"]["xgb_horizon5_v3"]
    result = _quarantine()
    assert f"sharpe={entry['sharpe']:.4f}" in result.stdout
    assert "sharpe=1.52" not in result.stdout


def test_the_registry_keeps_the_superseded_figures_for_audit():
    """Deleting the old claim would erase the audit trail."""
    entry = json.loads((ROOT / "ml/saved_models/registry.json").read_text())["versions"]["xgb_horizon5_v3"]
    superseded = entry["superseded_metrics"]
    # `superseded_metrics` holds the figure the LATEST correction replaced, which
    # after a second correction is the intermediate one, not the original 1.52.
    # The 1.52 lives in the history the caveat narrates. Asserting 1.52 here would
    # mean the second correction had never happened.
    assert superseded["sharpe"] != entry["sharpe"]
    assert "superseded_by" in superseded
    assert "1.52" in entry["metrics_caveat"], "the original claim must stay narrated"
    assert superseded["note"].startswith("These figures came from the evaluation")
    assert entry["metrics_correction_reason"]
    assert entry["metrics_corrected_at"]


def test_the_correction_did_not_promote_or_repoint_anything():
    """A metrics correction is not a promotion: bytes, state and pointer are fixed."""
    reg = json.loads((ROOT / "ml/saved_models/registry.json").read_text())
    entry = reg["versions"]["xgb_horizon5_v3"]
    assert entry["sha256"] == "dc7454d8b0cae44e34d2d6b2f2882021e24a01062500cf30792447b546c87ed4"
    assert entry["file"] == "ml/saved_models/advanced_oos.dc7454d8b0ca.pkl"
    assert entry["state"] == "quarantined"
    assert reg["active_version"] == "xgb_horizon5_v3"


def test_a_forged_ledger_still_fails_quarantine(tmp_path, monkeypatch):
    """Integrity is enforced in BOTH modes; only quality is quarantine-exempt.

    Without this, relaxing the Sharpe check would have made quarantine accept a
    ledger whose rows do not reconcile — trading a false failure for a false pass.
    """
    import ml.verify_model as vm

    ledger = json.loads((ROOT / "ml/saved_models/trade_evidence.json").read_text())
    ledger["symbols"][0]["trades"][0]["net_return"] += 5.0
    forged = tmp_path / "trade_evidence.json"
    forged.write_text(json.dumps(ledger))

    # Point the validator at the forged file while keeping the real artifact.
    monkeypatch.setattr(vm, "_TRADE_EVIDENCE", forged)
    passed, reason, metrics = vm.validate_trade_evidence(forged, ledger["model_sha256"])
    assert passed is False
    assert metrics == {}, "a non-reconciling ledger must produce no metrics at all"
    assert "reconcile" in reason
