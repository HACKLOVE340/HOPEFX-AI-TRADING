# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The committed paper-evidence ledger must stay a record of real trades.

`ml/saved_models/paper_evidence.json` is the only file in this repository that
claims trades happened. An earlier version of it was committed with 83 rows that
were all `quantity: 0.0` and carried no model digest — a file that looked like
evidence, would be cited as evidence, and described nothing. It was deleted rather
than annotated. This one was produced by the campaign and written by the project's
own recorder.

These tests pin the properties that make it evidence rather than a file:

* it declares itself `realized_paper_trades` and names the artifact it came from;
* its per-trade returns reconcile, so a hand-edited P&L would fail;
* it records the limitation of paper fills instead of implying venue execution;
* **it is short of the 600-trade bar, and says so.** A test asserting 600 would
  only pass if someone fabricated rows, which is precisely the failure to prevent.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

EVIDENCE = Path(__file__).resolve().parents[2] / "ml" / "saved_models" / "paper_evidence.json"

#: Gate D's realised-trade bar. Asserted as UNMET, never as met.
REQUIRED_TRADES = 600


@pytest.fixture(scope="module")
def ledger():
    if not EVIDENCE.exists():
        pytest.skip("no paper-evidence ledger has been written")
    return json.loads(EVIDENCE.read_text())


def test_it_declares_realised_paper_trades_and_binds_an_artifact(ledger):
    assert ledger.get("evidence_kind") == "realized_paper_trades"
    digest = ledger.get("model_sha256")
    assert isinstance(digest, str) and len(digest) == 64, (
        "the ledger does not bind a model digest, so it is indistinguishable from a "
        "hand-written one"
    )


def test_every_trade_row_reconciles(ledger):
    """net = raw - cost. A hand-edited P&L would break this."""
    rows = [t for group in ledger.get("symbols", []) for t in group.get("trades", [])]
    assert rows, "the ledger has no trade rows"

    mismatched = []
    for row in rows:
        raw, cost, net = row.get("raw_return"), row.get("cost_return"), row.get("net_return")
        if None in (raw, cost, net):
            mismatched.append((row.get("id"), "missing a return field"))
            continue
        if abs((raw - cost) - net) > 1e-9:
            mismatched.append((row.get("id"), f"{raw} - {cost} != {net}"))
        # A row with no quantity is the shape the deleted file had.
        if not row.get("quantity"):
            mismatched.append((row.get("id"), "zero quantity"))
    assert not mismatched, f"rows do not reconcile: {mismatched[:5]}"


def test_it_states_the_paper_fill_limitation(ledger):
    """No queue position, no depth, no rejection risk: an admission, not a footnote."""
    limits = ledger.get("paper_venue_limits")
    assert isinstance(limits, str) and limits.strip(), (
        "the ledger does not record what a paper fill cannot show"
    )
    lowered = limits.lower()
    assert "queue" in lowered or "depth" in lowered


def test_it_is_honestly_short_of_the_bar(ledger):
    """The bar is UNMET. Pinned so nobody 'fixes' the ledger by inventing rows.

    Also pins the arithmetic that makes 600 the number: the Sharpe gate needs
    SE <= 0.10, and SE = sqrt((1 + S^2/2)/n), so ~515 trades at this Sharpe. A
    ledger short of that cannot carry a promotion, whatever it reports.
    """
    import math

    n = sum(len(group.get("trades", [])) for group in ledger.get("symbols", []))
    assert n > 0
    assert n < REQUIRED_TRADES, (
        f"the ledger now holds {n} trades, at or above the {REQUIRED_TRADES} bar. "
        "If that is real, the campaign produced it and this test should be updated "
        "deliberately — but check it is not fabricated first."
    )

    sharpe = ledger.get("sharpe")
    if isinstance(sharpe, (int, float)) and sharpe > 0:
        se = math.sqrt((1 + sharpe**2 / 2) / n)
        assert se > 0.10, (
            f"SE {se:.4f} claims to meet the 0.10 bar at n={n}; that is arithmetically "
            "impossible at this Sharpe, so the figure is wrong"
        )
        needed = math.ceil((1 + sharpe**2 / 2) / 0.10**2)
        assert needed < REQUIRED_TRADES, (
            f"n required for SE<=0.10 is {needed}, which is at or above {REQUIRED_TRADES} "
            "— the bar may have become unreachable rather than merely unmet"
        )


def test_costs_are_measured_not_assumed(ledger):
    """Every row's cost must come from the fill, not from a configured constant.

    The ledger used to report `cost_bps_per_trade: 2.5` while every single
    `cost_return` was 0.0 — the paper broker reports `commission: 0.0` (its
    `commission_per_lot` defaults to zero and its real costs are paid in the fill
    PRICE via half-spread and slippage), and the recorder read that zero as a
    measured cost. A configured assumption was being presented as a measured
    charge: the strategy looked 2.5 bps/trade cheaper than it had to be.

    Now the cost is measured from the fill against the pre-slippage mid the
    broker records, and the configured figure is kept separately and labelled.
    """
    summary = ledger["summary"]
    rows = [row for group in ledger["symbols"] for row in group["trades"]]
    assert rows

    # The two numbers must be distinguishable by name. A single
    # `cost_bps_per_trade` field cannot say which of them it holds.
    assert "measured_cost_bps_per_trade" in summary, "measured cost is not reported"
    assert "configured_cost_bps_per_trade" in summary, "the assumption is not labelled as one"

    bases = {row.get("cost_basis") for row in rows}
    assert bases == {"measured_from_fill_vs_mid"}, (
        f"cost is not measured from the fill for every row: {sorted(b or 'MISSING' for b in bases)}"
    )
    # A measured cost of exactly zero on every row means the mids went missing
    # again and the measurement silently degraded to "no cost".
    assert any(row["cost_return"] > 0 for row in rows), "every measured cost is zero — mids are not being recorded"

    mean_bps = 10_000.0 * sum(row["cost_return"] for row in rows) / len(rows)
    assert mean_bps == pytest.approx(summary["measured_cost_bps_per_trade"], rel=1e-6)
    # The measurement must be consistent with the assumption it is compared to.
    # An order-of-magnitude disagreement means one of the two is wrong.
    assert 0.2 * summary["configured_cost_bps_per_trade"] <= mean_bps <= 5.0 * summary["configured_cost_bps_per_trade"]


def test_sharpe_se_is_the_gate_definition(ledger):
    """The ledger's SE must be the number the gate actually decides with.

    Two formulas coexisted: the recorder wrote `factor/sqrt(n)` (1.1043 here) while
    the gate computed `sqrt((1+S^2/2)/n)` (0.2506). A 4.41x disagreement over the
    same 82 trades, and the published "needs n>=515" came from the gate's figure
    while the ledger published the other. Both now import one definition.
    """
    from ml.sharpe_uncertainty import sharpe_standard_error

    summary = ledger["summary"]
    expected = sharpe_standard_error(summary["sharpe"], summary["n_trades"])
    assert summary["sharpe_se"] == pytest.approx(expected, rel=1e-9), (
        f"ledger SE {summary['sharpe_se']} != gate SE {expected}; the two formulas have diverged again"
    )


def test_the_ledger_is_compared_against_being_simply_long(ledger):
    """The 82 trades are 76 long / 6 short; the strategy must be compared to that.

    On a rising window a nearly-always-long strategy earns money with or without
    skill, so a win rate and a Sharpe alone say nothing. This pins that the
    comparison EXISTS and that its result is reported honestly — not that it
    flatters the strategy.
    """
    baseline_path = EVIDENCE.parent / "always_long_baseline.json"
    if not baseline_path.exists():
        pytest.skip("the always-long baseline has not been measured")
    baseline = json.loads(baseline_path.read_text())

    assert baseline["always_long"]["n_entries"] > 100, "the baseline did not measure a real window"
    assert baseline["same_per_trade_horizon_comparison_possible"] is False, (
        "the file must state that the comparison is not like-for-like, or a reader will subtract "
        "two averages taken over different exposures"
    )
    assert baseline.get("limitations"), "the baseline must state what it does not model"

    ledger_rows = [row for group in ledger["symbols"] for row in group["trades"]]
    long_share = sum(1 for r in ledger_rows if r["direction"] == "long") / len(ledger_rows)
    assert long_share >= 0.9, (
        f"the ledger is only {long_share:.2%} long, so the always-long comparison may no longer be "
        "the right one — re-examine rather than leaving a stale baseline in place"
    )


def test_the_verdict_reports_the_always_long_comparison():
    """A measured comparison nobody publishes is not a measured comparison."""
    verdict = EVIDENCE.parent.parent.parent / "docs" / "ML_SERVING_VERDICT.md"
    if not verdict.exists():
        pytest.skip("the verdict document is not present")
    body = verdict.read_text()
    assert "0.95 standard errors" in body or "0.95σ" in body or "0.95 " in body, (
        "the verdict must state how far the strategy's advantage is from zero"
    )
    assert "Always long" in body, "the verdict must publish the always-long row"
    assert "not like-for-like" in body.lower(), (
        "the verdict must say the two rows are not directly comparable"
    )
