# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Turn a classifier's out-of-sample probabilities into a tradeable verdict.

Why this module exists
======================
Every evaluation in this repository measures **bar-level accuracy**: did the
direction of the next bar match? That is the wrong unit, and it is wrong in the
flattering direction, for three separate reasons:

1. **It ignores cost.** A half-spread is paid on entry and exit whatever
   happens. A model can be right 53% of the time and still lose money if the
   average winning move is smaller than the round-trip cost.
2. **It ignores the majority baseline.** A market that rises 52% of the time
   makes 52% accuracy free. The owner's rule is explicit: passing the 50% null
   is not beating the base rate, and neither is "edge".
3. **It counts bars, not trades.** A strategy that fires on every bar and a
   strategy that fires on 5% of bars produce the same accuracy score and
   completely different P&L. Trade count is a first-class result, not a detail.

:func:`evaluate_trades` therefore reports, from the same probabilities:

* the **breakeven accuracy** the cost implies, so "is 53% good?" has an answer
  that does not depend on opinion;
* gross and net expectancy per trade, in basis points;
* a Sharpe with its standard error and the sample size behind it (the Sharpe
  gate in this repo wants N >= 600 trades and SE <= 0.10, and both come from
  here);
* the majority-baseline comparison *after* costs.

Costs are **measured, not invented**
====================================
The default cost profile is labelled with where the numbers came from. If a
caller passes costs they must say so; the returned dict carries
``cost_source`` so a report cannot present an assumed 3 bps as a measurement of
the venue.

This module does not decide whether a model may trade. It produces the numbers
that decision needs. Promotion remains disabled.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class CostProfile:
    """Round-trip trading cost, in basis points of notional.

    ``spread_bps`` is the *half*-spread paid on each side, so a round trip pays
    it twice. ``commission_bps`` is charged per side as well. Keeping them
    separate matters because one is a market property and the other a
    contractual one, and only the first changes with the venue's liquidity.
    """

    spread_bps: float
    commission_bps: float = 0.0
    slippage_bps: float = 0.0
    source: str = "assumed_default"

    @property
    def round_trip_bps(self) -> float:
        """Total cost of entering *and* leaving, in bps of notional."""
        return 2.0 * (self.spread_bps + self.commission_bps + self.slippage_bps)

    def as_dict(self) -> dict[str, Any]:
        return {
            "spread_bps_per_side": self.spread_bps,
            "commission_bps_per_side": self.commission_bps,
            "slippage_bps_per_side": self.slippage_bps,
            "round_trip_bps": round(self.round_trip_bps, 6),
            "source": self.source,
        }


#: The measured median half-spread for XAUUSD from the tick archive
#: (8,194,856 ticks -> median spread 1.53 bps). Notably tighter than the 3 bps
#: the older `ml/advanced_ai.py` assumed, which is why the source is recorded.
MEASURED_XAUUSD_COSTS = CostProfile(
    spread_bps=1.53,
    commission_bps=0.0,
    slippage_bps=0.0,
    source="measured: tick archive median half-spread 1.53 bps (8,194,856 ticks)",
)


def breakeven_accuracy(round_trip_bps: float, avg_move_bps: float) -> float | None:
    """Accuracy a binary direction call needs, net of cost, to break even.

    With a symmetric payoff the gross expectancy of a call that is right with
    probability p is ``(2p - 1) * avg_move``. Setting the net to zero:

        p* = 0.5 + (round_trip_cost / (2 * avg_move))

    The second term is why a small average move is fatal: cost is fixed per
    trade while the payoff scales with the move, so the required accuracy
    approaches certainty as the average move shrinks toward the cost.
    """
    if not math.isfinite(round_trip_bps) or round_trip_bps < 0:
        return None
    if not math.isfinite(avg_move_bps) or avg_move_bps <= 0:
        return None
    return 0.5 + (round_trip_bps / (2.0 * avg_move_bps))


def evaluate_trades(
    probabilities: Sequence[float],
    outcomes: Sequence[int],
    *,
    forward_returns_bps: Sequence[float] | None = None,
    costs: CostProfile | None = None,
    threshold: float = 0.5,
    annualisation_bars: float | None = None,
) -> dict[str, Any]:
    """Evaluate a classifier as a trade generator, net of cost.

    Parameters
    ----------
    probabilities
        Out-of-sample predicted probability of an up-move, one per bar.
    outcomes
        Realised 0/1 label for each bar.
    forward_returns_bps
        Realised signed return over the holding period, in basis points,
        aligned with ``probabilities``. Required for any P&L figure: without it
        the only honest output is accuracy, and a cost-adjusted expectancy
        cannot be computed at all.
    costs
        Round-trip cost. Defaults to the measured XAUUSD profile.
    threshold
        Probability above which the model goes long, below ``1 - threshold``
        short, and in between stands aside. Standing aside is a real decision:
        a model that always trades is not the same strategy as one that abstains
        on its uncertain bars, and the trade count reports which happened.
    annualisation_bars
        Bars per year, only used to report an annualised Sharpe alongside the
        per-trade one. The per-trade Sharpe is the primary figure and carries a
        standard error, which an annualised point estimate does not.

    Returns
    -------
    A dict with ``status``. When the inputs cannot support a measurement the
    status says so and the numeric fields are ``None`` — never 0.0, which would
    read as "measured zero cost".
    """
    probs = np.asarray(probabilities, dtype=float)
    labels = np.asarray(outcomes, dtype=float)

    if probs.ndim != 1 or labels.ndim != 1:
        return {"status": "invalid", "reason": "probabilities and outcomes must be 1-D"}
    if probs.size != labels.size:
        return {
            "status": "invalid",
            "reason": f"length mismatch: {probs.size} probabilities vs {labels.size} outcomes",
        }
    finite = np.isfinite(probs) & np.isfinite(labels)
    probs, labels = probs[finite], labels[finite]
    if probs.size == 0:
        return {"status": "insufficient_data", "reason": "no finite observations"}

    if np.any((probs < 0.0) | (probs > 1.0)):
        return {"status": "invalid", "reason": "probabilities must lie in [0, 1]"}
    if not np.all((labels == 0.0) | (labels == 1.0)):
        return {"status": "invalid", "reason": "outcomes must be binary 0/1"}

    profile = costs or MEASURED_XAUUSD_COSTS
    round_trip = profile.round_trip_bps

    # ── Signals: long above the threshold, short below its mirror ───────────
    #
    # The two conditions are mutually exclusive by construction. They were not:
    # `p >= threshold` and `p <= 1 - threshold` both hold at p == 0.5 when the
    # threshold is 0.5, so a bar that called nothing was counted as both a long
    # and a short on the same bar. A model with no opinion must stand aside.
    if not 0.5 <= threshold <= 1.0:
        return {
            "status": "invalid",
            "reason": f"threshold must lie in [0.5, 1.0], got {threshold!r}",
        }
    long_mask = probs >= threshold
    short_mask = probs <= (1.0 - threshold)
    # With threshold == 0.5 there is no abstention band and the model trades
    # every bar. That is a legitimate configuration but it must be visible.
    overlap = long_mask & short_mask
    if overlap.any():  # pragma: no cover - excluded by the bounds above
        short_mask = short_mask & ~overlap
    traded = long_mask | short_mask
    n_traded = int(traded.sum())

    # Direction the model called, and whether it was right.
    called_up = long_mask  # short implies a call for down, i.e. "not up"
    correct_all = ((probs >= 0.5) & (labels == 1.0)) | ((probs < 0.5) & (labels == 0.0))

    base_rate = float(labels.mean())
    majority = max(base_rate, 1.0 - base_rate)
    bar_accuracy = float(correct_all.mean())

    result: dict[str, Any] = {
        "status": "measured",
        "n_observations": int(probs.size),
        "n_trades": n_traded,
        "trade_rate": round(n_traded / probs.size, 4),
        "n_abstained": int(probs.size - n_traded),
        "abstention_band": [round(1.0 - threshold, 4), round(threshold, 4)],
        "base_rate": round(base_rate, 4),
        "majority_baseline_accuracy": round(majority, 4),
        "bar_accuracy": round(bar_accuracy, 4),
        "beats_majority_on_bars": bool(bar_accuracy > majority),
        "cost_profile": profile.as_dict(),
    }

    if n_traded:
        trade_accuracy = float(correct_all[traded].mean())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
        result["trade_accuracy"] = round(trade_accuracy, 4)
        result["trade_accuracy_se"] = round(
            math.sqrt(trade_accuracy * (1 - trade_accuracy) / n_traded), 4
        )
    else:
        result["trade_accuracy"] = None
        result["trade_accuracy_se"] = None

    # ── P&L, which requires realised returns ────────────────────────────────
    if forward_returns_bps is None:
        result.update(
            {
                "net_expectancy_bps": None,
                "gross_expectancy_bps": None,
                "breakeven_accuracy": None,
                "sharpe_per_trade": None,
                "sharpe_se": None,
                "pnl_status": "unmeasured",
                "pnl_reason": (
                    "no realised forward returns were supplied, so no cost-adjusted "
                    "expectancy exists. Accuracy alone cannot answer whether the model "
                    "makes money after the spread is paid."
                ),
            }
        )
        return result

    returns = np.asarray(forward_returns_bps, dtype=float)
    if returns.size != probs.size:
        if returns.size != len(probabilities):
            return {
                "status": "invalid",
                "reason": (
                    f"forward returns length {returns.size} does not match "
                    f"probabilities length {len(probabilities)}"
                ),
            }
        returns = returns[finite]
    returns = returns[finite]
    if returns.size != probs.size:
        return {"status": "invalid", "reason": "forward returns could not be aligned"}
    if not np.all(np.isfinite(returns)):
        return {"status": "invalid", "reason": "forward returns contain non-finite values"}

    avg_move = float(np.mean(np.abs(returns)))
    result["average_abs_move_bps"] = round(avg_move, 4)
    result["breakeven_accuracy"] = (
        round(breakeven_accuracy(round_trip, avg_move), 4)
        if breakeven_accuracy(round_trip, avg_move) is not None
        else None
    )

    if n_traded == 0:
        result.update(
            {
                "net_expectancy_bps": None,
                "gross_expectancy_bps": None,
                "sharpe_per_trade": None,
                "sharpe_se": None,
                "pnl_status": "no_trades",
                "pnl_reason": "the model never cleared the threshold, so there is no P&L",
            }
        )
        return result

    # Signed return the position earned: +move when long, -move when short.
    direction = np.where(long_mask, 1.0, -1.0)
    gross = direction * returns
    net = gross - round_trip  # cost paid on every trade, win or lose

    gross_traded = gross[traded]
    net_traded = net[traded]
    fwd_gross = np.abs(returns)[traded]

    mean_net = float(net_traded.mean())
    std_net = float(net_traded.std(ddof=1)) if n_traded > 1 else float("nan")
    sharpe = float(mean_net / std_net) if std_net and std_net > 0 else None
    # Standard error of a per-trade Sharpe (Lo 2002, iid approximation).
    sharpe_se = (
        math.sqrt((1.0 + 0.5 * sharpe**2) / n_traded)
        if sharpe is not None and n_traded > 1
        else None
    )

    win_rate = float((net_traded > 0).mean())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
    result.update(
        {
            "gross_expectancy_bps": round(float(gross_traded.mean()), 4),
            "net_expectancy_bps": round(mean_net, 4),
            "net_win_rate": round(win_rate, 4),
            "total_net_bps": round(float(net_traded.sum()), 2),
            "sharpe_per_trade": round(sharpe, 4) if sharpe is not None else None,
            "sharpe_se": round(sharpe_se, 4) if sharpe_se is not None else None,
            "pnl_status": "measured",
            "profitable_after_costs": bool(mean_net > 0),
        }
    )

    if sharpe is not None and sharpe_se is not None and annualisation_bars:
        result["sharpe_annualised_estimate"] = round(sharpe * math.sqrt(annualisation_bars), 3)
        result["sharpe_annualised_note"] = (
            "implied from the per-trade Sharpe; carries the same standard error and is "
            "not a separate measurement"
        )

    # ── Is the net expectancy distinguishable from zero? ────────────────────
    #
    # The mean of a noisy P&L series is a point estimate, and reporting it
    # without a test is how a +6 bps edge that is pure noise gets called a
    # result. This became concrete on the served XAUUSD model: net +6.50 bps
    # per trade, but t = 0.83, p = 0.41, Sharpe SE 0.048. Nothing.
    net_mean = float(net_traded.mean())
    t_stat = p_value = None
    if n_traded > 2 and std_net > 0:
        t_stat = net_mean / (std_net / math.sqrt(n_traded))
        try:
            from scipy import stats as _stats

            p_value = float(
                2.0 * (1.0 - _stats.t.cdf(abs(t_stat), df=n_traded - 1))
            )
        except Exception:  # pragma: no cover - scipy is a hard dependency elsewhere
            p_value = None
    result["net_expectancy_t_stat"] = round(t_stat, 4) if t_stat is not None else None
    result["net_expectancy_p_value"] = round(p_value, 4) if p_value is not None else None
    result["net_expectancy_significant"] = bool(p_value is not None and p_value < 0.05)

    # The blunt comparison the owner's rules require.
    breakeven = result["breakeven_accuracy"]
    if breakeven is not None:
        trade_accuracy = result["trade_accuracy"] or 0.0
        result["clears_breakeven_accuracy"] = bool(trade_accuracy >= breakeven)

        above_breakeven = trade_accuracy >= breakeven
        significant = result["net_expectancy_significant"]

        # A machine-readable code beside the prose verdict, so tests and report
        # consumers pin the outcome rather than the wording.
        if mean_net > 0 and significant:
            result["verdict_code"] = "pass"
        elif mean_net <= 0 and not above_breakeven:
            result["verdict_code"] = "loses_money"
        elif mean_net > 0:
            result["verdict_code"] = "unproven"
        else:
            result["verdict_code"] = "below_breakeven"

        if mean_net > 0 and not significant:
            # The most easily misreported state, and the one the served model is
            # actually in: a positive point estimate that carries no evidence.
            stat_text = (
                f"t={t_stat:.2f}, p={p_value:.2f}"
                if t_stat is not None and p_value is not None
                else "insufficient trades for a significance test"
            )
            result["verdict"] = (
                f"unproven: net expectancy {mean_net:+.2f} bps per trade "
                f"({stat_text}), {trade_accuracy:.2%} accuracy against a "
                f"{breakeven:.2%} breakeven. A positive mean over {n_traded} trades "
                "that cannot be distinguished from zero is not an edge"
            )
        elif mean_net > 0 and significant:
            result["verdict"] = (
                f"positive net expectancy of {mean_net:+.2f} bps per trade over "
                f"{n_traded} trades, significant at p={p_value:.4f} — a measurement, "
                "still not a promotion"
            )
        elif mean_net <= 0 and not above_breakeven:
            result["verdict"] = (
                f"loses money: {trade_accuracy:.2%} accuracy against a "
                f"{breakeven:.2%} breakeven for a {round_trip:.2f} bps round trip on a "
                f"{avg_move:.2f} bps average move"
            )
        else:
            result["verdict"] = (
                f"net expectancy {mean_net:+.2f} bps per trade does not beat the "
                "breakeven accuracy implied by the cost"
            )

        # Accuracy and P&L can disagree, and when they do the reason is the
        # payoff asymmetry. Say so rather than letting one number imply the other.
        if above_breakeven != (mean_net > 0):
            mean_win = float(fwd_gross[net_traded > 0].mean()) if (net_traded > 0).any() else None  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
            mean_loss = float(fwd_gross[net_traded < 0].mean()) if (net_traded < 0).any() else None  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
            result["accuracy_pnl_disagreement"] = {
                "above_breakeven_accuracy": above_breakeven,
                "positive_net_expectancy": bool(mean_net > 0),
                "mean_win_bps": round(mean_win, 3) if mean_win is not None else None,
                "mean_loss_bps": round(mean_loss, 3) if mean_loss is not None else None,
                "explanation": (
                    "breakeven_accuracy assumes a symmetric payoff. When wins are "
                    "larger than losses, positive expectancy coexists with accuracy "
                    "below the symmetric breakeven — and the reverse. Read the net "
                    "expectancy and its p-value, not the accuracy, when they disagree."
                ),
            }

    return result


def compare_to_always_long(
    probabilities: Sequence[float],
    outcomes: Sequence[int],
    *,
    forward_returns_bps: Sequence[float],
    costs: CostProfile | None = None,
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Score the model against the do-nothing-but-always-buy strategy.

    The majority baseline in accuracy terms is a *class-frequency* baseline. In
    P&L terms the comparable strategy is "hold long every bar", which pays cost
    once per round trip and captures the drift the base rate describes. A model
    that cannot beat standing long on the same bars has no reason to exist,
    because the alternative costs less to compute and to trust.
    """
    profile = costs or MEASURED_XAUUSD_COSTS
    returns = np.asarray(forward_returns_bps, dtype=float)
    finite = np.isfinite(returns)
    if not np.any(finite):
        return {"status": "insufficient_data", "reason": "no finite forward returns"}

    always_long_net = returns[finite] - profile.round_trip_bps
    baseline = {
        "n_trades": int(finite.sum()),
        "net_expectancy_bps": round(float(always_long_net.mean()), 4),
        "net_win_rate": round(float((always_long_net > 0).mean()), 4),  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
    }

    model = evaluate_trades(
        probabilities,
        outcomes,
        forward_returns_bps=forward_returns_bps,
        costs=profile,
        threshold=threshold,
    )
    if model.get("status") != "measured" or model.get("pnl_status") != "measured":
        return {
            "status": "unmeasured",
            "reason": "the model's P&L could not be measured, so no comparison exists",
            "always_long": baseline,
        }

    delta = model["net_expectancy_bps"] - baseline["net_expectancy_bps"]
    return {
        "status": "measured",
        "model_net_expectancy_bps": model["net_expectancy_bps"],
        "always_long": baseline,
        "delta_bps": round(delta, 4),
        "beats_always_long": bool(delta > 0),
        "verdict": (
            f"model earns {delta:+.2f} bps per trade relative to standing long; "
            + (
                "the simpler strategy dominates it"
                if delta <= 0
                else "this is a measured improvement, not yet a significance claim"
            )
        ),
        "cost_profile": profile.as_dict(),
    }


__all__ = [
    "CostProfile",
    "MEASURED_XAUUSD_COSTS",
    "breakeven_accuracy",
    "compare_to_always_long",
    "evaluate_trades",
]
