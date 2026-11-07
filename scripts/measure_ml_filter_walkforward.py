# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Does the ML-as-filter result survive a second window? — six of them, in fact.

`ml/ab_baseline.py` made one split and reported three numbers: the rule baseline
at 0.5952, the ML alone at 0.5833, and the ML used as a *filter* over the rule at
0.617 with a Sharpe of 3.89 against the rule's 2.86. The first two are why Gate M
is red. The third is the only configuration anyone has measured that beats the
rule at all, and it was measured **once**, on 756 bars — one window, one split,
one calibration.

A single window cannot separate "the filter helps" from "this split happened to
suit it". That is the same failure mode as reading 0.5734 as an edge because the
window contained synthetic flat bars. So this script walks the same split
forward: truncated frames, each ending later than the last, one year of OOS
behind every one of them, and it reports the filter's advantage per fold rather
than in aggregate — because an advantage that appears in five windows and
collapses in the sixth is a different fact from one that appears in all six.

It is a *measurement* tool. It writes
`ml/saved_models/ab_filter_walkforward.json` and never touches the registry, the
active pointer, or any promotion decision.

Usage
-----
    python scripts/measure_ml_filter_walkforward.py --csv data/XAUUSD_40Y.csv
    python scripts/measure_ml_filter_walkforward.py --smoke --folds 3
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

logger = logging.getLogger("measure_ml_filter_walkforward")

REPORT_PATH = _ROOT / "ml" / "saved_models" / "ab_filter_walkforward.json"

#: Where the folds end, as a fraction of the frame. The first starts late enough
#: that the training window is not a sliver; the last is the whole series, which
#: is the split `ml/ab_baseline.py` already reported.
DEFAULT_END_FRACTIONS: tuple[float, ...] = (0.60, 0.68, 0.76, 0.84, 0.92, 1.00)


@dataclass
class Fold:
    """One anchored split's three readings, or the reason it could not be read."""

    end_fraction: float
    bars: int = 0
    oos_bars: int = 0
    baseline: dict[str, Any] = field(default_factory=dict)
    ml: dict[str, Any] = field(default_factory=dict)
    ml_filter: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    @property
    def filter_beats_baseline_sharpe(self) -> bool | None:
        if self.error or not self.baseline or not self.ml_filter:
            return None
        return self.ml_filter["sharpe"] > self.baseline["sharpe"]

    @property
    def filter_beats_baseline_return(self) -> bool | None:
        if self.error or not self.baseline or not self.ml_filter:
            return None
        return self.ml_filter["mean_return"] > self.baseline["mean_return"]

    def as_dict(self) -> dict[str, Any]:
        return {
            "end_fraction": self.end_fraction,
            "bars": self.bars,
            "oos_bars": self.oos_bars,
            "baseline": self.baseline,
            "ml": self.ml,
            "ml_filter": self.ml_filter,
            "filter_beats_baseline_sharpe": self.filter_beats_baseline_sharpe,
            "filter_beats_baseline_return": self.filter_beats_baseline_return,
            "error": self.error,
        }


def _folds(df, end_fractions, *, horizon: int, oos_years: float, n_estimators: int) -> list[Fold]:
    from ml.ab_baseline import run_ab

    out: list[Fold] = []
    for fraction in end_fractions:
        end = int(round(len(df) * fraction))
        frame = df.iloc[:end]
        fold = Fold(end_fraction=fraction, bars=len(frame))
        try:
            report = run_ab(
                frame, horizon=horizon, oos_years=oos_years, n_estimators=n_estimators
            )
        except Exception as exc:  # a fold that cannot be read is a result, not a crash
            fold.error = f"{type(exc).__name__}: {exc}"
            logger.warning("fold %.2f unreadable: %s", fraction, fold.error)
            out.append(fold)
            continue
        fold.oos_bars = int(report["oos_bars"])
        fold.baseline = report["baseline"]
        fold.ml = report["ml"]
        fold.ml_filter = report["ml_as_filter"]
        logger.info(
            "fold %.2f (n=%d, oos=%d): rule acc=%.4f sh=%.2f | ml acc=%.4f sh=%.2f | filter acc=%.4f sh=%.2f",
            fraction,
            fold.bars,
            fold.oos_bars,
            report["baseline"]["accuracy"],
            report["baseline"]["sharpe"],
            report["ml"]["accuracy"],
            report["ml"]["sharpe"],
            report["ml_as_filter"]["accuracy"],
            report["ml_as_filter"]["sharpe"],
        )
        out.append(fold)
    return out


def summarise(folds: list[Fold]) -> dict[str, Any]:
    """The per-fold verdict, in counts — never a single pooled average.

    Pooling would hide the case this script exists to find: a filter that wins
    big in one window and loses in the rest averages out to "wins slightly".
    """
    readable = [f for f in folds if f.error is None and f.baseline and f.ml_filter]
    sharpe_wins = [f for f in readable if f.filter_beats_baseline_sharpe]
    return_wins = [f for f in readable if f.filter_beats_baseline_return]
    ml_wins = [f for f in readable if f.ml["accuracy"] > f.baseline["accuracy"]]

    def _mean(values: list[float]) -> float | None:
        return round(float(np.mean(values)), 4) if values else None

    summary: dict[str, Any] = {
        "folds_attempted": len(folds),
        "folds_readable": len(readable),
        "folds_unreadable": len(folds) - len(readable),
        "filter_beats_rule_sharpe": len(sharpe_wins),
        "filter_beats_rule_return": len(return_wins),
        "ml_beats_rule_accuracy": len(ml_wins),
        "mean_baseline_sharpe": _mean([f.baseline["sharpe"] for f in readable]),
        "mean_filter_sharpe": _mean([f.ml_filter["sharpe"] for f in readable]),
        "mean_baseline_return": _mean([f.baseline["mean_return"] for f in readable]),
        "mean_filter_return": _mean([f.ml_filter["mean_return"] for f in readable]),
        "mean_baseline_accuracy": _mean([f.baseline["accuracy"] for f in readable]),
        "mean_ml_accuracy": _mean([f.ml["accuracy"] for f in readable]),
        "mean_filter_accuracy": _mean([f.ml_filter["accuracy"] for f in readable]),
        "total_filter_trades": sum(int(f.ml_filter["trades"]) for f in readable),
    }
    if not readable:
        summary["verdict"] = (
            "no fold could be read: the filter's advantage was never measured, which is "
            "not the same as measuring that it is absent"
        )
    elif len(sharpe_wins) == len(readable):
        summary["verdict"] = (
            f"the filter beat the rule on risk-adjusted return in all {len(readable)} windows — "
            "a consistent result on this series, still one series and one horizon"
        )
    elif len(sharpe_wins) * 2 > len(readable):
        summary["verdict"] = (
            f"the filter beat the rule on risk-adjusted return in {len(sharpe_wins)} of "
            f"{len(readable)} windows — a majority, not a property of the filter"
        )
    elif sharpe_wins:
        summary["verdict"] = (
            f"the filter beat the rule in only {len(sharpe_wins)} of {len(readable)} windows — "
            "the single-window result does not generalise to the neighbouring ones"
        )
    else:
        summary["verdict"] = (
            f"the filter never beat the rule across {len(readable)} windows — the 0.617/3.89 "
            "reading was that split, not the filter"
        )
    return summary


def run(
    *,
    csv: str | None = None,
    smoke: bool = False,
    folds: int | None = None,
    end_fractions: tuple[float, ...] | None = None,
    horizon: int = 5,
    oos_years: float = 1.0,
    n_estimators: int = 300,
) -> dict[str, Any]:
    import ml.ab_baseline as ab

    if smoke:
        df = ab._synthetic_ohlcv()
        n_estimators = 120
        fractions = end_fractions or DEFAULT_END_FRACTIONS[-2:]
    elif csv:
        df = ab._load_csv(csv)
        fractions = end_fractions or DEFAULT_END_FRACTIONS
    else:
        raise ValueError("pass --csv or --smoke")

    if folds is not None:
        step = len(DEFAULT_END_FRACTIONS) / max(int(folds), 1)
        picked = [DEFAULT_END_FRACTIONS[min(int(i * step), len(DEFAULT_END_FRACTIONS) - 1)] for i in range(folds)]
        fractions = tuple(dict.fromkeys(picked))

    measured = _folds(
        df, fractions, horizon=horizon, oos_years=oos_years, n_estimators=n_estimators
    )
    report = {
        "source": "smoke:synthetic" if smoke else str(csv),
        "bars": int(len(df)),
        "horizon": horizon,
        "oos_years_per_fold": oos_years,
        "end_fractions": list(fractions),
        "folds": [f.as_dict() for f in measured],
        "summary": summarise(measured),
        # Said out loud in the artefact itself, because the next reader will be
        # looking for a number to promote on and there is not one here.
        "promotion": "none — this is a measurement of a configuration, not a candidate",
    }
    return report


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Walk the ML-as-filter split forward")
    ap.add_argument("--csv", type=str, default=None)
    ap.add_argument("--smoke", action="store_true", help="synthetic data, fast")  # healer: ignore — argparse help text, not production data
    ap.add_argument("--folds", type=int, default=None, help="how many of the anchored folds to run")
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--oos-years", type=float, default=1.0)
    ap.add_argument("--out", type=str, default=str(REPORT_PATH))
    args = ap.parse_args()

    report = run(
        csv=args.csv,
        smoke=args.smoke,
        folds=args.folds,
        horizon=args.horizon,
        oos_years=args.oos_years,
        n_estimators=120 if args.smoke else 300,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    summary = report["summary"]
    logger.info("=" * 72)
    logger.info(
        "ML-AS-FILTER WALK FORWARD — %d/%d folds readable",
        summary["folds_readable"],
        summary["folds_attempted"],
    )
    logger.info(
        "  filter beat rule on Sharpe: %d/%d | on mean return: %d/%d",
        summary["filter_beats_rule_sharpe"],
        summary["folds_readable"],
        summary["filter_beats_rule_return"],
        summary["folds_readable"],
    )
    logger.info("  VERDICT: %s", summary["verdict"])
    logger.info("  Report → %s", out)
    logger.info("=" * 72)


if __name__ == "__main__":
    main()
