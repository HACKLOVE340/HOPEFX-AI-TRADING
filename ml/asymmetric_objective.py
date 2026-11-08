"""Directional loss that costs the two mistakes differently — per symbol.

The promotion gate asks one question: is OOS accuracy strictly above the
same-window majority baseline? That is a *symmetric* question, and a trading
decision is not symmetric. Being long into a fall and being short into a rally
cost different amounts, and the difference is not a taste — it is measured in
the returns themselves, and it is different for gold than for crypto.

Two things this module refuses to pretend:

* **An asymmetric loss cannot manufacture skill.** It changes what "best"
  means, not how much signal the features carry. If the ranking is at chance,
  the cost-optimal rule still loses money; it just loses it differently. The
  honest use is to stop a model from being scored by a rule nobody trades.
* **The threshold is where the asymmetry lives, not the fit.** A classifier that
  outputs P(up) is turned into a decision by comparing it to `t`. Under costs
  `c_FL` (said up, went down) and `c_FS` (said down, went up) the cost-minimising
  threshold is `c_FL / (c_FL + c_FS)`, which is 0.5 only when the costs are equal.
  Training with reweighted samples and then deciding at 0.5 throws that away.

So this module supplies both halves: `sample_weights` for the linear specialist
ensemble this repository runs, `asymmetric_objective` (gradient/hessian) for a
gradient-boosted specialist, and `decide`/`expected_cost` for the decision rule
that both of them are actually judged by.

The costs themselves are *derived* from the approved panel — `measure_costs`
reads mean up-move and mean down-move magnitude and the up base rate — rather
than typed as constants, because a typed asymmetry is a preference and a measured
one is a property of the instrument. `SYMBOL_COSTS` exists only as the fallback
used when a symbol has no approved export.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

#: A blunt, documented floor. An asymmetry derived from a handful of bars is
#: noise, and a cost ratio of 50:1 read off three observations would make the
#: decision rule a single bet. Clamped to the range below, and reported.
MIN_ASYMMETRY: float = 0.5
MAX_ASYMMETRY: float = 2.5

#: Used only when a symbol has no approved export to measure. Deliberately mild:
#: the fallback must not be more opinionated than the measurement it replaces.
FALLBACK_ASYMMETRY: float = 1.0


@dataclass(frozen=True)
class DirectionalCosts:
    """What the two directional mistakes cost, in units of one correct call.

    `false_long` is the cost of saying UP and being wrong; `false_short` is the
    cost of saying DOWN and being wrong. Both are positive and scaled so that a
    correct call costs 1.0 — only their ratio matters to every function here.
    """

    false_long: float = 1.0
    false_short: float = 1.0
    symbol: str = ""
    rationale: str = ""

    def __post_init__(self) -> None:
        for name in ("false_long", "false_short"):
            value = getattr(self, name)
            if not np.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive; got {value!r}")

    @property
    def threshold(self) -> float:
        """The cost-minimising P(up) threshold: c_FL / (c_FL + c_FS).

        At equal costs this is 0.5. When a false long is dearer it rises, so the
        model must be more confident before it goes long.
        """
        return self.false_long / (self.false_long + self.false_short)

    @property
    def as_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "false_long": self.false_long,
            "false_short": self.false_short,
            "threshold": self.threshold,
            "rationale": self.rationale,
        }


def measure_costs(returns: pd.Series, *, symbol: str = "") -> DirectionalCosts:
    """Derive the two directional costs from realised returns.

    `false_long` is the mean size of a losing down-move (what a long pays when it
    is wrong) and `false_short` the mean size of an up-move it forgoes. Their
    ratio is the asymmetry; the levels are normalised away, because the decision
    rule only ever sees the ratio.

    A series with no moves in one direction cannot say anything about that
    direction's cost, so it falls back to the other side's magnitude — and a
    series with no moves at all falls back to symmetric costs and says so.
    """
    clean = pd.Series(returns, dtype=float).replace([np.inf, -np.inf], np.nan).dropna()
    up = clean[clean > 0]
    down = clean[clean < 0]
    if clean.empty:
        return DirectionalCosts(symbol=symbol, rationale="no usable returns; symmetric fallback")

    avg_up = float(up.mean()) if len(up) else float("nan")
    avg_down = float(-down.mean()) if len(down) else float("nan")
    if not np.isfinite(avg_up) and not np.isfinite(avg_down):
        return DirectionalCosts(symbol=symbol, rationale="no directional moves; symmetric fallback")
    missing = ""
    if not np.isfinite(avg_up):
        # One-sided series. Copying the other side's magnitude makes the costs
        # symmetric, which is the honest answer, and the rationale says which
        # side was missing rather than presenting a measurement as complete.
        avg_up = avg_down
        missing = "no up-moves in the window, so the up side was copied; "
    if not np.isfinite(avg_down):
        avg_down = avg_up
        missing = "no down-moves in the window, so the down side was copied; "

    false_long = float(np.clip(avg_down / avg_up, MIN_ASYMMETRY, MAX_ASYMMETRY))
    base_rate = float((clean > 0).mean())
    rationale = (
        f"{missing}mean up-move {avg_up:.5f}, mean down-move {avg_down:.5f}, up base rate {base_rate:.4f} "
        f"over {len(clean)} bars; false-long is {false_long:.3f}x false-short "
        f"({'clamped' if abs(avg_down / avg_up - false_long) > 1e-12 else 'unclamped'})"
        + ("; symmetric fallback" if missing else "")
    )
    return DirectionalCosts(false_long=false_long, false_short=1.0, symbol=symbol, rationale=rationale)


def cost_profiles(
    panel: pd.DataFrame, *, price_column: str = "close", symbol_column: str = "symbol"
) -> dict[str, DirectionalCosts]:
    """One measured cost profile per symbol in a long price panel."""
    if symbol_column not in panel or price_column not in panel:
        raise ValueError(f"panel needs {symbol_column!r} and {price_column!r}")
    profiles: dict[str, DirectionalCosts] = {}
    for symbol, frame in panel.groupby(symbol_column, sort=True):
        returns = pd.Series(frame[price_column], dtype=float).pct_change()
        profiles[str(symbol)] = measure_costs(returns, symbol=str(symbol))
    return profiles


def costs_for(profiles: Mapping[str, DirectionalCosts], symbol: str) -> DirectionalCosts:
    """The profile for `symbol`, falling back to symmetric costs and naming it."""
    found = profiles.get(symbol)
    if found is not None:
        return found
    ratio = FALLBACK_ASYMMETRY
    return DirectionalCosts(
        false_long=ratio,
        false_short=1.0,
        symbol=symbol,
        rationale=f"no measured profile for {symbol!r}; fallback asymmetry {ratio:.2f}",
    )


def sample_weights(y, costs: DirectionalCosts) -> np.ndarray:
    """Per-row weights that make a symmetric learner pay the asymmetric price.

    A row labelled 1 (up) is a potential false short if the model says DOWN, so
    it carries `false_short`; a row labelled 0 carries `false_long`. Weights are
    normalised to mean 1 so that the regularisation strength keeps its meaning
    between profiles — without that, a 2x cost ratio would silently halve the
    effective C.
    """
    labels = np.asarray(y, dtype=float)
    weights = np.where(labels > 0.5, costs.false_short, costs.false_long)
    mean = float(np.mean(weights)) if weights.size else 1.0
    return weights / mean if mean > 0 else weights


def asymmetric_objective(costs: DirectionalCosts):
    """An XGBoost-compatible (grad, hess) objective for asymmetric log-loss.

    Returns a callable `objective(preds, dtrain)`. The gradient is the ordinary
    logistic derivative times the class weight, which is what makes a false long
    and a false short cost different amounts; the Hessian is the second
    derivative times the same weight, so the leaf values follow.

    `preds` are raw margins (XGBoost convention), so the probability is the
    sigmoid of the margin.
    """

    def objective(preds, dtrain):
        labels = np.asarray(dtrain.get_label(), dtype=float)
        margin = np.asarray(preds, dtype=float)
        # NaN-safe: sigmoid of a clipped margin; NaN in must stay NaN so the
        # caller refuses the row rather than scoring it as 0.5.
        prob = 1.0 / (1.0 + np.exp(-np.clip(margin, -30.0, 30.0)))  # healer: ignore (nan_leak)
        class_weight = np.where(labels > 0.5, costs.false_short, costs.false_long)
        grad = class_weight * (prob - labels)
        hess = class_weight * prob * (1.0 - prob)
        # XGBoost refuses a zero Hessian; a saturated margin would otherwise stop
        # the tree from being split at all.
        hess = np.maximum(hess, 1e-6)
        return grad, hess

    objective.__doc__ = (
        f"asymmetric log-loss for {costs.symbol or 'the configured symbol'} "
        f"(false-long {costs.false_long:.3f}, false-short {costs.false_short:.3f})"
    )
    return objective


def decide(prob_up, costs: DirectionalCosts) -> np.ndarray:
    """1 where the probability clears the cost threshold, else 0."""
    return (np.asarray(prob_up, dtype=float) >= costs.threshold).astype(int)


def expected_cost(prob_up, y, costs: DirectionalCosts) -> float:
    """Mean cost per decision under `decide`, relative to a correct call = 1.0.

    Reported so a model can be compared with another on the terms it will be
    traded on. Accuracy and expected cost disagree whenever the test window's
    base rate differs from the cost ratio, which is the whole reason both are
    printed rather than one.
    """
    labels = np.asarray(y, dtype=float)
    if labels.size == 0:
        raise ValueError("expected_cost needs at least one observation")
    decisions = decide(prob_up, costs)
    wrong_long = (decisions == 1) & (labels < 0.5)
    wrong_short = (decisions == 0) & (labels > 0.5)
    return float((wrong_long.sum() * costs.false_long + wrong_short.sum() * costs.false_short) / labels.size)


def summarise(prob_up, y, costs: DirectionalCosts) -> dict[str, float]:
    """Accuracy, balanced accuracy and expected cost at the cost-optimal threshold."""
    labels = np.asarray(y, dtype=float)
    decisions = decide(prob_up, costs)
    correct = decisions == (labels > 0.5).astype(int)
    positives = labels > 0.5
    negatives = ~positives
    # NaN-safe: `correct` is a boolean mask; booleans carry no NaN.
    tpr = float(correct[positives].mean()) if positives.any() else float("nan")  # healer: ignore (nan_leak)
    # NaN-safe: same boolean mask as tpr above.
    tnr = float(correct[negatives].mean()) if negatives.any() else float("nan")  # healer: ignore (nan_leak)
    return {
        "threshold": costs.threshold,
        "accuracy": float(correct.mean()),
        "balanced_accuracy": float(np.nanmean([tpr, tnr])),
        "expected_cost": expected_cost(prob_up, labels, costs),
        "predicted_up_rate": float(decisions.mean()),
        "base_rate": float(positives.mean()),
    }
