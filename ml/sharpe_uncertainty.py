# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
"""One definition of the Sharpe ratio's standard error.

Why this module exists
----------------------
There were two, and they disagreed by 4.41x on the same ledger.

`scripts/record_paper_trade_evidence.py` wrote ``sharpe_se = factor / sqrt(n)``
into the evidence file. `ml/verify_model.py` computed
``sqrt((1 + S²/2) / n)`` and made the promotion decision from that. On the 82-trade
ledger those give **1.1043** and **0.2506**. An external review found the
disagreement, and it matters for a specific reason: the sample-size requirement
quoted in the correction register (n >= 515 for SE <= 0.10) came from the gate's
formula, while a reader of the evidence file would see numbers that imply a
requirement of 10,000 trades. Neither figure was wrong on its own terms — they
measure different quantities — which is exactly why having both is the defect.

Which formula is right, and why
------------------------------
For a Sharpe estimator, Lo (2002) gives, under i.i.d. returns::

    SE(S) ≈ sqrt((1 + S²/2) / n)

This is the standard error OF THE SHARPE RATIO, so it is the one that answers
"how uncertain is this risk-adjusted number", which is what the promotion gate is
asking. It is used here.

``factor / sqrt(n)`` is the standard error of a MEAN of per-period returns scaled
by the annualisation factor. That is a different statistic: it describes the
uncertainty in the mean, not in mean/volatility. It was almost certainly written
that way because it is the more familiar formula, and it was never compared against
the gate's — which is the real failure: not choosing the wrong formula, but having
two that nobody cross-checked.

The one caveat that keeps this honest
-------------------------------------
Lo's formula assumes i.i.d. returns. Trade returns are not i.i.d. — they overlap in
time, cluster in volatility, and share a regime — so ``sqrt((1 + S²/2)/n)``
*understates* the true uncertainty. It is therefore the optimistic bound. Using it
is defensible for a gate only because it is the same formula the 0.10 threshold was
calibrated against and it errs toward rejecting fewer candidates; a gate that
understated uncertainty while demanding MORE evidence would be safe, and this one
does not. Stated here so nobody later reads the number as a rigorous inference.

``--required-n`` returns the sample size at which SE first meets the threshold,
which is where the 515 figure in the register comes from.
"""

from __future__ import annotations

import math

#: The gate's fixed annualisation convention (OD-06). Carried here so this module
#: can state it, but it does NOT enter the Sharpe standard error — see the module
#: docstring. It scales the point estimate, not the uncertainty around it.
ANNUALISATION_FACTOR = 10.0

#: The gate's requirement on the standard error of the Sharpe estimate.
REQUIRED_SHARPE_SE = 0.10


def sharpe_standard_error(sharpe: float, n_trades: int) -> float:
    """Lo (2002) standard error of a Sharpe ratio estimated from *n_trades*.

    Deliberately NOT annualisation-dependent: annualising a Sharpe scales the point
    estimate and its standard error by the same factor, so expressing the result in
    per-trade or annualised units changes both and leaves the ratio unchanged. The
    gate compares against 0.10 in the same units it computed the Sharpe in, and this
    function must be called the same way.

    Returns ``inf`` for a non-positive *n_trades* rather than raising: a caller with
    no trades has maximal uncertainty, and a crash here would be a worse answer than
    the truth.
    """
    if n_trades <= 0:
        return math.inf
    if not math.isfinite(sharpe):
        return math.inf
    return math.sqrt((1.0 + 0.5 * sharpe * sharpe) / n_trades)


def required_n_for(sharpe: float, *, required_se: float = REQUIRED_SHARPE_SE) -> int:
    """Smallest trade count whose Sharpe standard error meets *required_se*.

    This is where the "600-trade bar" comes from arithmetic rather than taste: at a
    Sharpe of 2.88 the answer is 515, and 600 carries a margin. Quoting the bar
    without this derivation invites someone to lower it.
    """
    if required_se <= 0:
        raise ValueError("required_se must be positive")
    if not math.isfinite(sharpe):
        raise ValueError("sharpe must be finite")
    return math.ceil((1.0 + 0.5 * sharpe * sharpe) / (required_se * required_se))


def meets_gate(sharpe: float, n_trades: int, *, required_se: float = REQUIRED_SHARPE_SE) -> tuple[bool, str]:
    """Whether a Sharpe estimate is precise enough, with the reason either way."""
    se = sharpe_standard_error(sharpe, n_trades)
    if se <= required_se:
        return True, f"SE={se:.4f} meets {required_se}"
    needed = required_n_for(sharpe, required_se=required_se)
    return False, (
        f"SE={se:.4f} exceeds {required_se} at n={n_trades}; "
        f"{needed} trades are needed at this Sharpe"
    )
