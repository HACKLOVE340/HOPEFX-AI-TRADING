# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The Sharpe annualisation factor decides the verdict, so it must be pinioned.

OD-06 (owner decision 2026-11-14): keep factor 10. On the shipped ledger:

    mean/std = 0.0682
    factor 10        -> Sharpe 0.6822  -> FAILS the 1.0 gate
    factor sqrt(252) -> Sharpe 1.0830  -> PASSES it

The convention alone decides promotion. That is not a reason to change it — it is
the reason a change must be impossible to make quietly. These tests fail if the
factor moves, if the threshold moves, or if the two move together.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
VERIFY = ROOT / "ml" / "verify_model.py"
LEDGER = ROOT / "ml" / "saved_models" / "trade_evidence.json"


def _source() -> str:
    return VERIFY.read_text()


def test_the_gate_still_rejects_any_factor_but_ten():
    src = _source()
    assert "must equal the gate's fixed factor 10" in src, (
        "the fixed-factor refusal was removed or reworded; a ledger can now pick "
        "its own annualisation and a weak model can manufacture a pass"
    )
    assert re.search(r"if factor != 10:", src)


def test_the_required_sharpe_is_still_one():
    """If this moves, the annualisation decision has been undone."""
    m = re.search(r"_REQUIRED_SHARPE\s*=\s*([0-9.]+)", _source())
    assert m, "the Sharpe threshold was renamed or removed"
    assert float(m.group(1)) == 1.0


def test_the_reconstruction_pins_the_same_factor():
    src = (ROOT / "scripts" / "reconstruct_trade_evidence.py").read_text()
    assert "ANNUALIZATION_FACTOR = 10" in src


def test_the_shipped_ledger_declares_the_gate_factor():
    assert json.loads(LEDGER.read_text())["annualization_factor"] == 10


def test_the_two_conventions_are_not_equivalent_here():
    """The whole point, recomputed from the live ledger rather than asserted.

    If this ever stops being true — because the model's edge grew — the decision
    stops mattering and the document must say so rather than keep citing it.
    """
    summary = json.loads(LEDGER.read_text())["summary"]
    per_trade = summary["mean_net_return"] / summary["std_net_return"]

    at_ten = per_trade * 10
    at_sqrt252 = per_trade * math.sqrt(252)

    assert at_ten < 1.0, "the model now passes at factor 10; OD-06's premise changed"
    assert at_sqrt252 > 1.0, (
        "sqrt(252) no longer flips the verdict; the finding that the convention "
        "decides promotion is no longer true and must be withdrawn"
    )


def test_gate_m_still_uses_a_different_factor_and_that_is_recorded():
    """Two conventions still coexist. Documented, not unified — OD-06 chose to
    keep factor 10 for the gate rather than re-standardise everything."""
    ab = (ROOT / "ml" / "ab_baseline.py").read_text()
    assert "np.sqrt(periods_per_year)" in ab
    doc = (ROOT / "docs" / "audit" / "MODEL_METRICS_RECONCILIATION.md").read_text()
    assert "1.587" in doc, "the ratio between the two conventions is no longer documented"


# ── the same guarantees, by running the gate rather than reading its text ─────
#
# The tests above read ml/verify_model.py as text, so a refactor that kept the
# sentence but broke the branch would still pass. These call the gate itself on
# the shipped ledger with only the factor changed.


def _gate_with_factor(tmp_path, factor):
    from ml.verify_model import validate_trade_evidence

    data = json.loads(LEDGER.read_text())
    data["annualization_factor"] = factor
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(data))
    return validate_trade_evidence(path, data["model_sha256"], require_realized=False)


def test_the_gate_threshold_is_one_when_imported():
    from ml import verify_model

    assert verify_model._REQUIRED_SHARPE == 1.0


@pytest.mark.parametrize("factor", [252, math.sqrt(252), 11, 9.99])
def test_the_gate_refuses_a_ledger_that_picks_its_own_factor(tmp_path, factor):
    ok, reason, _ = _gate_with_factor(tmp_path, factor)
    assert ok is False
    assert reason == "trade evidence annualization_factor must equal the gate's fixed factor 10"


def test_factor_ten_reaches_the_sharpe_check_and_the_shipped_ledger_fails_it(tmp_path):
    """With the gate's own factor the ledger is judged on its cost-charged Sharpe, below 1.0.

    Since ADR 0076 the gate charges the measured cost per trade (4.11 bps), so the shipped
    ledger reads 0.6262 here, not the 0.6822 gross figure in the module docstring.
    """
    ok, reason, metrics = _gate_with_factor(tmp_path, 10)
    assert ok is False
    assert reason.startswith(f"verified trade Sharpe={metrics['sharpe']:.4f} at ")
    assert "does not meet gate" in reason
    assert metrics["sharpe"] < 1.0
    assert metrics["sharpe"] == pytest.approx(0.6262, abs=5e-5)
