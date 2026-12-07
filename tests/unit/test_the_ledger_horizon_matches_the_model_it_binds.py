# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The ledger must measure the horizon the model actually predicts.

Found while investigating why Gate M reports Sharpe 2.889 for the same cost
assumption under which the ledger reports 0.684.

`scripts/reconstruct_trade_evidence.py` builds each row from
`close.shift(-1) / close` — a ONE-BAR forward return. The registry records
`horizon: 5` for `xgb_horizon5_v3`, and the probabilities in the ledger come from
that model. So the ledger measures what a position earned over one bar while the
model holds for five.

That is a real defect in labelling: the ledger measures one bar, the model holds
five, and the file never says so.

THE OBVIOUS HYPOTHESIS WAS WRONG, AND THIS IS WHY THE TESTS ARE SHAPED THIS WAY.
A 1-bar Sharpe "should" understate a 5-bar Sharpe by about sqrt(5), and
0.6841 * sqrt(5) = 1.5297 — against the superseded registry figure of 1.52. That
coincidence suggested the removed claim might have been correct after all. It is
not: rebuilding the ledger at horizon 5 gives Sharpe 0.6822, because going from
1 bar to 5 scales the mean and the standard deviation by the same ~2.07 and
leaves mean/std unchanged. sqrt(H) applies to the dispersion of independent
increments, not to their mean.

So these tests assert the mismatch exists AND that it does not change the
verdict — the second half matters most, because it is what makes Gate D's red
survive an input that was wrong. A test that only pinned the mismatch would let
someone "fix" the horizon and quietly conclude the model passes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "ml" / "saved_models" / "trade_evidence.json"
REGISTRY = ROOT / "ml" / "saved_models" / "registry.json"
SCRIPT = ROOT / "scripts" / "reconstruct_trade_evidence.py"


@pytest.fixture(scope="module")
def entry() -> dict:
    return json.loads(REGISTRY.read_text())["versions"]["xgb_horizon5_v3"]


def test_the_registry_says_the_model_predicts_five_bars_ahead(entry):
    assert entry["horizon"] == 5, (
        "the model's horizon changed; the discrepancy this module documents was "
        "measured against horizon 5 and must be re-derived"
    )


def test_the_reconstruction_measures_at_the_models_horizon():
    """INVERTED when the defect was fixed — it used to assert `shift(-1)`.

    Deleting this would let the script silently go back to 1 bar, which is how the
    mismatch survived in the first place.
    """
    source = SCRIPT.read_text()
    assert "MEASURED_HORIZON = 5" in source
    assert "shift(-MEASURED_HORIZON)" in source
    assert "shift(-1)" not in source, (
        "the reconstruction is back to a fixed 1-bar forward return; the ledger no "
        "longer measures what the model predicts"
    )


def test_the_ledger_declares_its_horizon_and_it_matches_the_registry(entry):
    """INVERTED: absence was the defect; now the field must exist AND agree."""
    ledger = json.loads(LEDGER.read_text())
    assert ledger.get("horizon") == entry["horizon"], (
        f"ledger horizon {ledger.get('horizon')!r} vs registry {entry['horizon']!r}"
    )


def test_the_gate_refuses_a_ledger_that_disagrees_with_the_registry(tmp_path, entry):
    """Declaring a horizon is only useful if a disagreement is a refusal."""
    from ml.verify_model import validate_trade_evidence

    ledger = json.loads(LEDGER.read_text())
    ledger["horizon"] = 1
    path = tmp_path / "wrong_horizon.json"
    path.write_text(json.dumps(ledger))

    passed, reason, _ = validate_trade_evidence(
        path, ledger["model_sha256"], require_realized=False, expected_horizon=entry["horizon"]
    )
    assert passed is False
    assert "horizon" in reason


def test_the_ledger_now_measures_the_models_horizon_and_still_fails(entry):
    """The measurement that killed the sqrt(5) hypothesis — kept as a test.

    Recomputed here rather than trusted from a document: a 1-bar construction
    reports 0.6841 and a 5-bar construction reports 0.6822. Both fail. If a
    future change makes the horizon matter, this fails and the claim that Gate D
    is robust to it must be withdrawn.
    """
    import numpy as np
    import pandas as pd

    close = (
        pd.read_csv(ROOT / "data" / "XAUUSD_40Y.csv", parse_dates=["Date"])
        .set_index("Date")
        .sort_index()["close"]
    )
    ledger = json.loads(LEDGER.read_text())
    rows = ledger["symbols"][0]["trades"]

    def sharpe_at(h: int) -> float:
        fwd = np.log(close.shift(-h) / close)
        out = []
        for row in rows:
            stamp = pd.Timestamp(row["bar"])
            if stamp not in fwd.index or pd.isna(fwd.loc[stamp]):
                continue
            side = 1.0 if row["direction"] == "long" else -1.0
            out.append(side * float(fwd.loc[stamp]) - 0.00025)
        a = np.array(out)
        return float(a.mean() / a.std(ddof=1) * 10)

    one, five = sharpe_at(1), sharpe_at(entry["horizon"])

    # The ledger's CURRENT figure is the horizon-5 one, because that is what it
    # measures now. It used to report the 1-bar figure, which is what made the
    # mismatch a defect rather than a footnote.
    assert abs(five - ledger["summary"]["sharpe"]) < 0.01, "the ledger no longer measures horizon 5"
    assert abs(one - five) < 0.10
    assert abs(five - one) < 0.10, (
        f"horizon {entry['horizon']} now gives Sharpe {five:.4f} against {one:.4f} at "
        "1 bar. The horizon DOES matter — withdraw the robustness claim in "
        "docs/audit/MODEL_METRICS_RECONCILIATION.md."
    )
    assert five < 1.0 and one < 1.0, "the model now clears the gate at some horizon"


def test_the_cost_convention_is_the_same_on_both_sides():
    """Checked while chasing the gap and found NOT to be a cause — recorded so
    nobody re-suspects it.

    Both charge 2.5 bps once per trade. An earlier reading of the numbers
    suggested the ledger charged half a round trip; it does not, and the flat
    0.00025 per row is 2.5 bps as a fraction.
    """
    ledger = json.loads(LEDGER.read_text())
    cost = ledger["summary"]["cost_bps_per_trade"]
    rows = [r["cost_return"] for r in ledger["symbols"][0]["trades"]]
    assert all(abs(c - cost / 10_000.0) < 1e-12 for c in rows)
    assert 'DEFAULT_COST_BPS = 2.5' in (ROOT / "ml" / "ab_baseline.py").read_text()


def test_the_annualisation_factors_differ_and_that_is_a_second_defect(entry):
    """Two different factors for one concept across two gates.

    Gate M: sqrt(252). Ledger: the gate's hardcoded 10. A ratio of 1.587 in the
    reported Sharpe, entirely from convention. Documented rather than changed,
    because `validate_trade_evidence` hard-rejects any factor but 10 and the
    threshold of 1.0 was presumably set against that convention.
    """
    import math

    ledger = json.loads(LEDGER.read_text())
    assert ledger["annualization_factor"] == 10
    gate_m = math.sqrt(252)
    assert abs(gate_m / 10 - 1.587) < 0.01
