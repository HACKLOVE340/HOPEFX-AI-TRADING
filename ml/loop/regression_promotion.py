"""Regression promotion gate (owner decision 2026-11-24): the classifier gate's discipline for a forecast.

The classifier desk (``ml.loop.promotion``) asks "does it beat the base rate,
and the incumbent by a margin, on a purged holdout, with a human approval?".
This module asks the same of a regression forecast such as HAR volatility:

* **Purged, embargoed out-of-sample evidence.** :class:`OOSEvidence` carries
  the walk-forward folds on the date axis and every label's end date. Each
  fold is checked with ``ml.validation.purged_cv.assert_no_leakage`` (purge
  and embargo), and every scored row must lie in a validation fold. A leak, an
  in-sample row, or a non-finite prediction refuses the evaluation.
* **Baseline comparison.** The challenger's squared-error loss is compared
  with a named baseline's (persistence, HAR, ...) row by row on the SAME rows;
  a moving-block bootstrap over dates gives the CI of the mean loss
  differential and a one-sided p. Lower bound <= 0 fails; an unmeasurable CI
  refuses.
* **Multiple testing.** ``family_pvalues`` (every other trial declared in the
  same family) is REQUIRED, with no default, and Holm is applied over the
  family including this trial. A caller cannot get a single-trial p by
  forgetting the argument.
* **Margin over the incumbent.** Skill is ``1 - MSE / MSE(baseline)``. The
  challenger must beat the incumbent's skill by ``margin`` (no incumbent: the
  baseline, skill 0), and with an incumbent the paired loss differential
  against it must also have a CI lower bound > 0.
* **Human approval, never automatic.** :class:`RegressionPromotionDesk`
  records challenger and incumbent as ``ml.experiment_tracker`` runs, approval
  is ``ExperimentStore.approve`` (a human who is not the proposer), and
  :meth:`RegressionPromotionDesk.promote` only returns and logs an eligibility
  decision. It writes no registry, no skill ledger and no model file:
  activating an eligible forecast is a separate, owner-reviewed change.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from ml.validation.block_bootstrap import date_block_bootstrap
from ml.experiment_tracker import DatasetRef, ExperimentStore, Threshold, promotion_eligible
from ml.validation.multiple_testing import holm_adjust
from ml.validation.purged_cv import LeakageError, assert_no_leakage

UTC = timezone.utc
METRIC = "oos_skill_vs_baseline"
DEFAULT_MARGIN = 0.01
DEFAULT_ALPHA = 0.05


class RegressionPromotionRefused(RuntimeError):
    def __init__(self, reasons: Sequence[str]) -> None:
        self.reasons = tuple(reasons)
        super().__init__("; ".join(self.reasons))


@dataclass(frozen=True)
class OOSEvidence:
    """Out-of-sample rows of one walk-forward, with the folds that produced them.

    ``folds`` and ``label_end`` index the sorted unique dates of ``dates``:
    ``label_end[i]`` is the last date index sample ``i``'s label depends on.
    """

    dataset_id: str
    y: tuple[float, ...]
    dates: tuple[str, ...]  # ISO date of each scored row
    folds: tuple[tuple[tuple[int, ...], tuple[int, ...]], ...]  # (train, validation) on the date axis
    label_end: tuple[int, ...]
    embargo_fraction: float = 0.0
    all_dates: tuple[str, ...] = ()  # the full date axis the folds index; defaults to unique(dates)

    @property
    def date_axis(self) -> tuple[str, ...]:
        return self.all_dates or tuple(sorted(set(self.dates)))

    @property
    def sha256(self) -> str:
        body = json.dumps(
            {"y": list(self.y), "dates": list(self.dates), "folds": [list(map(list, f)) for f in self.folds]},
            sort_keys=True,
        )
        return hashlib.sha256(body.encode()).hexdigest()

    def problems(self) -> list[str]:
        out: list[str] = []
        if len(self.y) != len(self.dates) or not self.y:
            return ["evidence has no rows, or y and dates differ in length"]
        if not all(math.isfinite(float(v)) for v in self.y):
            out.append("evidence has a non-finite target")
        if not self.folds:
            return out + ["evidence has no walk-forward folds"]
        axis = self.date_axis
        if len(self.label_end) != len(axis):
            return out + ["label_end does not cover the date axis"]
        validation: set[int] = set()
        for k, (train, val) in enumerate(self.folds):
            try:
                assert_no_leakage(list(train), list(val), list(self.label_end), embargo_fraction=self.embargo_fraction)
            except LeakageError as exc:
                out.append(f"fold {k} leaks: {exc}")
            if val and min(val) <= max(train or (-1,)):
                out.append(f"fold {k} trains on dates after its validation start (not walk-forward)")
            validation.update(val)
        pos = {d: i for i, d in enumerate(axis)}
        stray = sum(1 for d in self.dates if pos.get(d) not in validation)
        if stray:
            out.append(f"{stray} scored rows are not in any validation fold (in-sample)")
        return out


@dataclass(frozen=True)
class Forecast:
    name: str
    predictions: tuple[float, ...]


@dataclass(frozen=True)
class RegressionEvaluation:
    won: bool
    reasons: tuple[str, ...]
    margin: float
    alpha: float
    family_size: int
    challenger: str
    baseline: str
    incumbent: str | None
    challenger_metrics: Mapping[str, float]
    incumbent_metrics: Mapping[str, float] | None
    dataset: Mapping[str, Any]


def _losses(evidence: OOSEvidence, fc: Forecast) -> np.ndarray:
    p = np.asarray(fc.predictions, dtype=float)
    if len(p) != len(evidence.y):
        raise ValueError(f"forecast {fc.name!r} has {len(p)} predictions for {len(evidence.y)} rows")
    if not np.all(np.isfinite(p)):
        raise ValueError(f"forecast {fc.name!r} has a non-finite prediction")
    return (np.asarray(evidence.y, dtype=float) - p) ** 2


def evaluate_regression_challenger(
    evidence: OOSEvidence,
    *,
    challenger: Forecast,
    baseline: Forecast,
    incumbent: Forecast | None,
    family_pvalues: Sequence[float | None],
    margin: float = DEFAULT_MARGIN,
    alpha: float = DEFAULT_ALPHA,
    block_dates: int = 20,
    n_boot: int = 2000,
    seed: int = 42,
) -> RegressionEvaluation:
    if margin < 0:
        raise ValueError("margin must be >= 0")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be in (0, 1)")
    if isinstance(family_pvalues, (str, bytes)) or not isinstance(family_pvalues, Sequence):
        raise TypeError("family_pvalues must be the p-values of the other trials in the declared family")
    manifest = {"dataset_id": evidence.dataset_id, "sha256": evidence.sha256, "n": len(evidence.y)}

    def refused(reasons: Sequence[str]) -> RegressionEvaluation:
        return RegressionEvaluation(
            False,
            tuple(f"evaluation refused: {r}" for r in reasons),
            margin,
            alpha,
            len(family_pvalues) + 1,
            challenger.name,
            baseline.name,
            incumbent.name if incumbent else None,
            {},
            None,
            manifest,
        )

    problems = evidence.problems()
    if problems:
        return refused(problems)
    try:
        l_ch = _losses(evidence, challenger)
        l_base = _losses(evidence, baseline)
        l_inc = _losses(evidence, incumbent) if incumbent is not None else None
    except ValueError as exc:
        return refused([str(exc)])
    dates = np.asarray(evidence.dates)
    vs_base = date_block_bootstrap(l_base - l_ch, dates, block=block_dates, n_boot=n_boot, seed=seed)
    if vs_base is None:
        return refused(["the loss-differential CI is unmeasurable (fewer than two blocks of dates)"])
    p_holm = holm_adjust([vs_base["p"], *family_pvalues])[0]
    mse_base = float(l_base.mean())
    if mse_base <= 0:
        return refused(["the baseline has zero error: skill is undefined"])

    def skill(losses: np.ndarray) -> float:
        return 1.0 - float(losses.mean()) / mse_base

    cm = {
        "oos_mse": float(l_ch.mean()),
        "oos_mse_baseline": mse_base,
        METRIC: skill(l_ch),
        "oos_loss_diff_ci_low_vs_baseline": vs_base["ci_low"],
        "oos_loss_diff_ci_high_vs_baseline": vs_base["ci_high"],
        "oos_p_vs_baseline": vs_base["p"],
        "oos_p_holm_vs_baseline": p_holm,
        "oos_n": float(len(l_ch)),
        "family_size": float(len(family_pvalues) + 1),
    }
    reasons: list[str] = []
    if vs_base["ci_low"] <= 0:
        reasons.append(
            f"does not beat baseline {baseline.name!r}: loss-differential CI lower bound {vs_base['ci_low']:.4g} <= 0"
        )
    if p_holm >= alpha:
        reasons.append(f"Holm-adjusted p {p_holm:.3g} over a family of {len(family_pvalues) + 1} is not below {alpha}")
    im: dict[str, float] | None = None
    inc_skill = 0.0
    if l_inc is not None and incumbent is not None:
        vs_inc = date_block_bootstrap(l_inc - l_ch, dates, block=block_dates, n_boot=n_boot, seed=seed + 1)
        inc_skill = skill(l_inc)
        im = {"oos_mse": float(l_inc.mean()), "oos_mse_baseline": mse_base, METRIC: inc_skill}
        if vs_inc is None:
            return refused(["the CI against the incumbent is unmeasurable"])
        cm["oos_loss_diff_ci_low_vs_incumbent"] = vs_inc["ci_low"]
        if vs_inc["ci_low"] <= 0:
            reasons.append(
                f"does not beat incumbent {incumbent.name!r}: paired CI lower bound {vs_inc['ci_low']:.4g} <= 0"
            )
    bar = inc_skill + margin
    if cm[METRIC] < bar:
        reasons.append(
            f"{METRIC} {cm[METRIC]:.4f} does not beat {'incumbent' if incumbent else 'baseline'} + margin {bar:.4f}"
        )
    return RegressionEvaluation(
        not reasons,
        tuple(reasons),
        margin,
        alpha,
        len(family_pvalues) + 1,
        challenger.name,
        baseline.name,
        incumbent.name if incumbent else None,
        cm,
        im,
        manifest,
    )


@dataclass(frozen=True)
class RegressionProposal:
    proposal_id: str
    component: str
    proposer: str
    challenger_run_id: str
    incumbent_run_id: str
    evaluation: RegressionEvaluation
    artifact_path: str


@dataclass
class RegressionPromotionDesk:
    """Records, approves and decides. It never activates anything."""

    tracker: ExperimentStore
    decision_log: Path
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    _proposals: dict[str, RegressionProposal] = field(default_factory=dict)

    @staticmethod
    def _thresholds(margin: float) -> dict[str, Threshold]:
        return {METRIC: Threshold(higher_is_better=True, max_regression=-margin)}

    def _log(self, event: Mapping[str, Any]) -> None:
        self.decision_log.parent.mkdir(parents=True, exist_ok=True)
        with open(self.decision_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": self.clock().isoformat(), **event}, sort_keys=True, default=str) + "\n")

    def propose(
        self,
        *,
        component: str,
        artifact_path: str | Path,
        evaluation: RegressionEvaluation,
        proposer: str,
        git_commit: str,
        feature_set_id: str,
        hyperparameters: Mapping[str, Any] | None = None,
        seed: int = 0,
    ) -> RegressionProposal:
        ref = DatasetRef(str(evaluation.dataset["dataset_id"]), str(evaluation.dataset["sha256"]))
        inc_name = evaluation.incumbent or f"baseline:{evaluation.baseline}"
        inc_id = self.tracker.start_run(
            author=proposer,
            git_commit=git_commit,
            entrypoint=f"ml.loop.regression_promotion:incumbent:{inc_name}",
            datasets=[ref],
            feature_set_id=feature_set_id,
            hyperparameters={"role": "incumbent"},
            seed=seed,
        )
        self.tracker.finish_run(inc_id, metrics=dict(evaluation.incumbent_metrics or {METRIC: 0.0}))
        run_id = self.tracker.start_run(
            author=proposer,
            git_commit=git_commit,
            entrypoint=f"ml.loop.regression_promotion:challenger:{evaluation.challenger}",
            datasets=[ref],
            feature_set_id=feature_set_id,
            hyperparameters=dict(hyperparameters or {})
            | {"margin": evaluation.margin, "alpha": evaluation.alpha, "family_size": evaluation.family_size},
            seed=seed,
            parent_baseline_run_id=inc_id,
        )
        metrics = dict(evaluation.challenger_metrics) or {METRIC: -1.0}
        metrics["won_evaluation"] = 1.0 if evaluation.won else 0.0
        self.tracker.finish_run(run_id, metrics=metrics, artifact_paths=[artifact_path])
        prop = RegressionProposal(run_id, component, proposer, run_id, inc_id, evaluation, str(artifact_path))
        self._proposals[run_id] = prop
        self._log(
            {
                "event": "proposed",
                "proposal_id": run_id,
                "component": component,
                "won": evaluation.won,
                "reasons": list(evaluation.reasons),
            }
        )
        return prop

    def approve(self, proposal_id: str, approver: str) -> None:
        self.tracker.approve(proposal_id, approver)  # refuses the author and automated identities
        self._log({"event": "approved", "proposal_id": proposal_id, "approver": approver})

    def promote(self, proposal_id: str) -> dict[str, Any]:
        """Decide eligibility. On success the decision is logged; nothing is activated."""
        prop = self._proposals.get(proposal_id)
        if prop is None:
            raise RegressionPromotionRefused([f"unknown proposal {proposal_id!r}"])
        run = self.tracker.get(prop.challenger_run_id)
        reasons: list[str] = []
        if not prop.evaluation.won:
            reasons.append("challenger did not win its evaluation")
            reasons.extend(prop.evaluation.reasons)
        elig = promotion_eligible(run, self.tracker, self._thresholds(prop.evaluation.margin))
        reasons.extend(elig.reasons)
        if reasons:
            self._log({"event": "refused", "proposal_id": proposal_id, "reasons": reasons})
            raise RegressionPromotionRefused(reasons)
        record = {
            "event": "eligible",
            "proposal_id": proposal_id,
            "component": prop.component,
            "approvals": list(run.approvals),
            "activated": False,
            "note": "eligible for an owner-reviewed activation change; this desk registers and activates nothing",
            "evaluation": asdict(prop.evaluation),
        }
        self._log(record)
        return record


__all__ = [
    "Forecast",
    "METRIC",
    "OOSEvidence",
    "RegressionEvaluation",
    "RegressionPromotionDesk",
    "RegressionPromotionRefused",
    "RegressionProposal",
    "evaluate_regression_challenger",
]
