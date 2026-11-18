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
