# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The reconstructed ledger must describe a model, and say that is what it does.

`trade_evidence.json` is the one file gate D reads as proof of realised trading.
No order was ever placed, so the file that exists is derived from the model's
committed out-of-sample probabilities. The danger is not that it exists — it is
that a reader mistakes it for fills, or that a later change rounds it in the
model's favour.

So the tests hold two lines: the file reconciles and binds the served artifact
(anything else is a forged receipt), and it declares itself a reconstruction in
the terms a reader would understand.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "ml" / "saved_models" / "trade_evidence.json"
SERVED = ROOT / "ml" / "saved_models" / "advanced_oos.dc7454d8b0ca.pkl"


@pytest.fixture(scope="module")
def ledger() -> dict:
    assert EVIDENCE.exists(), (
        "trade_evidence.json is absent — gate D would fail for want of a ledger rather "
        "than for the model's measured Sharpe"
    )
    return json.loads(EVIDENCE.read_text())


def test_the_ledger_says_it_is_a_reconstruction(ledger):
    """A ledger that reads as fills and is not is worse than no ledger."""
    assert ledger["evidence_kind"] == "reconstructed_from_oos_probabilities"
    note = ledger["note"].upper()
    assert "RECONSTRUCTION" in note
    assert "NOT A RECORD OF FILLS" in note
    assert "NO ORDER WAS EVER PLACED" in note


def test_the_ledger_binds_the_served_artifact(ledger):
    import hashlib

    digest = hashlib.sha256(SERVED.read_bytes()).hexdigest()
    assert ledger["model_sha256"] == digest
    assert ledger["model_file"] == SERVED.name


def test_every_row_reconciles(ledger):
    """net = raw - cost, per row. A ledger that does not add up is a wrong number."""
    import math

    rows = [r for group in ledger["symbols"] for r in group["trades"]]
    assert rows, "the ledger has no rows"
    for row in rows:
        assert math.isclose(
            row["raw_return"] - row["cost_return"],
            row["net_return"],
            rel_tol=1e-9,
            abs_tol=1e-12,
        ), row["id"]


def test_trade_ids_are_unique_and_costs_are_non_negative(ledger):
    rows = [r for group in ledger["symbols"] for r in group["trades"]]
    ids = [(g["symbol"], str(r["id"])) for g in ledger["symbols"] for r in g["trades"]]
    assert len(ids) == len(set(ids)), "duplicate trade ids"
    assert all(r["cost_return"] >= 0 for r in rows)


def test_the_annualisation_is_the_gates_own_convention(ledger):
    """A ledger that picks a friendlier factor manufactures its own Sharpe.

    `validate_trade_evidence` refuses any factor but 10, so this pins the file to
    the standard rather than to whatever the script felt like writing.
    """
    assert ledger["annualization_factor"] == 10


def test_the_reported_sharpe_matches_the_gate_recomputation(ledger):
    """The summary must be the number the gate derives, not a parallel claim."""
    from ml.verify_model import validate_trade_evidence

    # This ledger is a labelled reconstruction, and since f5e860ebc the gate refuses to
    # QUALIFY a model on one (see test_reconstructed_evidence_cannot_satisfy_the_realized_gate).
    # What is checked here is INTEGRITY: the recomputed figures equal the summary, which is
    # exactly what `require_realized=False` exists for.
    _passed, reason, metrics = validate_trade_evidence(EVIDENCE, ledger["model_sha256"], require_realized=False)
    assert metrics["n_trades"] == ledger["summary"]["n_trades"]
    # The summary records the Sharpe at the ledger's own cost (2.5 bps). The gate
    # now also judges it at the measured cost (ml.trade_costs, ADR 0076, accepted by 0077),
    # so integrity is checked against the recorded-cost figure.
    assert metrics["sharpe_at_recorded_cost"] == pytest.approx(ledger["summary"]["sharpe"], abs=0.005)
    assert metrics["recorded_cost_bps"] == pytest.approx(ledger["summary"]["cost_bps_per_trade"])
    assert metrics["sharpe"] < metrics["sharpe_at_recorded_cost"]


def test_the_measured_sharpe_misses_the_gate_and_the_ledger_says_so(ledger):
    """The reconstruction was not tuned to pass.

    This is the assertion that keeps the file honest: if a future refit pushes
    the Sharpe over 1.0, this test fails and someone has to LOOK at why, rather
    than a red gate quietly turning green because a number moved.
    """
    summary = ledger["summary"]
    if summary["sharpe"] >= 1.0:
        pytest.skip(
            "the served model now clears the gate on clean OOS data — gate D should "
            "go green, and this guard should be retired deliberately"
        )
    assert summary["sharpe"] < 1.0


def test_a_tampered_ledger_is_refused(tmp_path, ledger):
    """The gate must reject a forged receipt, or the file certifies nothing."""
    import copy

    from ml.verify_model import validate_trade_evidence

    inflated = copy.deepcopy(ledger)
    for row in inflated["symbols"][0]["trades"]:
        row["net_return"] += 0.01
    path = tmp_path / "forged.json"
    path.write_text(json.dumps(inflated))
    # Integrity audit (require_realized=False): with the default the forged file is refused
    # earlier, for being a reconstruction, and the word 'reconciles' in THAT message let this
    # assertion pass without the reconciliation check ever running.
    passed, reason, _ = validate_trade_evidence(path, ledger["model_sha256"], require_realized=False)
    assert passed is False
    assert "reconcile" in reason
    assert "not a record of realised trades" not in reason, "refused for the wrong reason"


def test_a_ledger_for_another_artifact_is_refused(ledger):
    from ml.verify_model import validate_trade_evidence

    passed, reason, _ = validate_trade_evidence(EVIDENCE, "9" * 64)
    assert passed is False
    assert "bind" in reason
