# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Challenger vs incumbent evaluation and governed promotion (WP-4).

One decision record for both promotion ledgers:

* :func:`evaluate_challenger` scores challenger and incumbent on the SAME
  purged, time-ordered holdout (refused if the split leaks) with the metrics
  ``ml.oos_skill.skill_over_base_rate_check`` reads. A challenger wins only if
  it passes the base-rate skill rule itself AND its AUC lower bound beats the
  incumbent's by ``margin``.
* :class:`PromotionDesk.propose` records both as runs in
  ``ml.experiment_tracker`` (the incumbent is the challenger's baseline, the
  margin is the tracker ``Threshold``), win or lose.
* :meth:`PromotionDesk.approve` is ``ExperimentStore.approve``: a human who is
  not the proposer.
* :meth:`PromotionDesk.promote` asks ``promotion_eligible`` (approval,
  artifact hash, margin) and refuses with its reasons; otherwise it updates the
  component skill ledger and, if a ``registry_promoter`` was given, the model
  registry (whose own gates still apply) — the ledger file is replaced only
  after the registry call succeeds, and every outcome is appended to one
  decision log.

Nothing here activates without approval, loosens a gate, or places an order.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ml.component_skill import LEDGER_PATH, LEDGER_SCHEMA, skill_weight
from ml.experiment_tracker import DatasetRef, ExperimentStore, Threshold, promotion_eligible
from ml.loop.datasets import LoopDataset
from ml.loop.interfaces import Candidate, Predictor
from ml.oos_skill import block_bootstrap_auc_ci

UTC = timezone.utc
METRIC = "oos_auc_ci_low"
DEFAULT_MARGIN = 0.01


class PromotionRefused(RuntimeError):
    def __init__(self, reasons: Sequence[str]) -> None:
        self.reasons = tuple(reasons)
        super().__init__("; ".join(self.reasons))


def holdout_metrics(
    predict: Predictor, dataset: LoopDataset, *, block_len: int = 5, seed: int = 42
) -> dict[str, float]:
    """Accuracy, majority baseline and AUC CI lower bound on the holdout only."""
    rows = list(dataset.holdout)
    y = [int(r.target >= 0.5) for r in rows]
    p = [float(v) for v in predict([dict(r.features) for r in rows])]
    if len(p) != len(y) or not all(math.isfinite(v) for v in p):
        raise ValueError("predictor returned the wrong number of values or a non-finite value")
    n = len(y)
    acc = sum(int((pi >= 0.5) == bool(yi)) for pi, yi in zip(p, y, strict=True)) / n
    up = sum(y) / n
    ci = block_bootstrap_auc_ci(y, p, block_len=min(block_len, max(1, n // 2)), seed=seed)
    return {
        "oos_accuracy": round(acc, 6),
        "oos_majority_baseline_accuracy": round(max(up, 1.0 - up), 6),
        # Unmeasurable CI is recorded as 0.0: it can never pass the > 0.5 rule.
        METRIC: round(ci[0], 6) if ci is not None else 0.0,
        "oos_n": float(n),
    }


@dataclass(frozen=True)
class Evaluation:
    won: bool
    reasons: tuple[str, ...]
    margin: float
    challenger_metrics: Mapping[str, float]
    incumbent_metrics: Mapping[str, float] | None
    dataset: Mapping[str, Any]


def evaluate_challenger(
    challenger: Predictor, incumbent: Predictor | None, dataset: LoopDataset, *, margin: float = DEFAULT_MARGIN
) -> Evaluation:
    if margin < 0:
        raise ValueError("margin must be >= 0")
    leaks = dataset.overlap()
    if leaks:
        return Evaluation(False, tuple(f"dataset refused: {p}" for p in leaks), margin, {}, None, dataset.manifest())
    if not dataset.train:
        return Evaluation(
            False, ("dataset refused: no training rows survive the purge",), margin, {}, None, dataset.manifest()
        )
    cm = holdout_metrics(challenger, dataset)
    im = holdout_metrics(incumbent, dataset) if incumbent is not None else None
    reasons: list[str] = []
    _, passed, why = skill_weight(cm)
    if not passed:
        reasons.append(f"challenger fails the base-rate skill rule: {why}")
    bar = (im[METRIC] if im is not None else 0.5) + margin
    if cm[METRIC] < bar:
        reasons.append(f"{METRIC} {cm[METRIC]:.4f} does not beat incumbent+margin {bar:.4f}")
    return Evaluation(not reasons, tuple(reasons), margin, cm, im, dataset.manifest())


@dataclass(frozen=True)
class Proposal:
    proposal_id: str  # = challenger tracker run id
    component: str
    proposer: str
    challenger_run_id: str
    incumbent_run_id: str
    evaluation: Evaluation
    artifact_path: str


@dataclass
class PromotionDesk:
    tracker: ExperimentStore
    decision_log: Path
    ledger_path: Path = LEDGER_PATH
    #: e.g. ``lambda name: ModelRegistry().promote(name)`` — its own gates still run.
    registry_promoter: Callable[[str], Any] | None = None
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    _proposals: dict[str, Proposal] = field(default_factory=dict)

    def _thresholds(self, margin: float) -> dict[str, Threshold]:
        # compare(): regression if (run - baseline) < margin.
        return {METRIC: Threshold(higher_is_better=True, max_regression=-margin)}

    def _log(self, event: Mapping[str, Any]) -> None:
        self.decision_log.parent.mkdir(parents=True, exist_ok=True)
        with open(self.decision_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": self.clock().isoformat(), **event}, sort_keys=True, default=str) + "\n")

    def propose(
        self,
        *,
        component: str,
        candidate: Candidate,
        evaluation: Evaluation,
        dataset: LoopDataset,
        proposer: str,
        git_commit: str,
        incumbent_name: str = "incumbent",
    ) -> Proposal:
        ref = DatasetRef(dataset.dataset_id, dataset.sha256)
        inc_id = self.tracker.start_run(
            author=proposer,
            git_commit=git_commit,
            entrypoint=f"ml.loop.promotion:incumbent:{incumbent_name}",
            datasets=[ref],
            feature_set_id=candidate.feature_set_id,
            hyperparameters={"role": "incumbent"},
            seed=candidate.seed,
        )
        self.tracker.finish_run(inc_id, metrics=dict(evaluation.incumbent_metrics or {METRIC: 0.5}))
        run_id = self.tracker.start_run(
            author=proposer,
            git_commit=git_commit,
            entrypoint=f"ml.loop.promotion:challenger:{candidate.name}",
            datasets=[ref],
            feature_set_id=candidate.feature_set_id,
            hyperparameters=dict(candidate.hyperparameters)
            | {"margin": evaluation.margin, "consumer": candidate.consumer},
            seed=candidate.seed,
            parent_baseline_run_id=inc_id,
        )
        metrics = dict(evaluation.challenger_metrics) or {METRIC: 0.0}
        metrics["won_evaluation"] = 1.0 if evaluation.won else 0.0
        self.tracker.finish_run(run_id, metrics=metrics, artifact_paths=[candidate.artifact_path])
        prop = Proposal(run_id, component, proposer, run_id, inc_id, evaluation, str(candidate.artifact_path))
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
        prop = self._proposals.get(proposal_id)
        if prop is None:
            raise PromotionRefused([f"unknown proposal {proposal_id!r}"])
        run = self.tracker.get(prop.challenger_run_id)
        reasons: list[str] = []
        if not prop.evaluation.won:
            reasons.append("challenger did not win its evaluation")
            reasons.extend(prop.evaluation.reasons)
        elig = promotion_eligible(run, self.tracker, self._thresholds(prop.evaluation.margin))
        reasons.extend(elig.reasons)
        if getattr(self, "require_dsr", False):
            dsr_ok, dsr_info = check_selection_bias(
                self.tracker,
                entrypoint=getattr(self, "dsr_entrypoint", None) or prop.component,
                min_dsr=getattr(self, "min_dsr", 0.95),
            )
            if not dsr_ok:
                reasons.append(f"selection-bias DSR guard refused: {dsr_info.get('reason', 'below threshold')}")
        if reasons:
            self._log({"event": "refused", "proposal_id": proposal_id, "reasons": reasons})
            raise PromotionRefused(reasons)

        metrics = {k: v for k, v in run.metrics.items() if k != "won_evaluation"}
        weight, passed, why = skill_weight(metrics)
        raw = json.loads(self.ledger_path.read_text(encoding="utf-8")) if self.ledger_path.is_file() else {}
        if raw.get("schema", LEDGER_SCHEMA) != LEDGER_SCHEMA:
            raise PromotionRefused([f"skill ledger schema {raw.get('schema')!r} is not {LEDGER_SCHEMA}"])
        raw.setdefault("schema", LEDGER_SCHEMA)
        components = raw.setdefault("components", {})
        previous = components.get(prop.component)
        components[prop.component] = {
            "kind": (previous or {}).get("kind", "model"),
            "identity": run.artifacts.get(prop.artifact_path),
            "measured_at": self.clock().isoformat(),
            "metrics": metrics,
            "weight": weight,
            "passed": passed,
            "reason": why,
            "promotion_run_id": run.run_id,
            "approvals": list(run.approvals),
        }
        fd, tmp = tempfile.mkstemp(dir=str(self.ledger_path.parent), prefix=".ledger.", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(raw, fh, indent=1, sort_keys=False)
                fh.write("\n")
            registry_result = None
            if self.registry_promoter is not None:
                registry_result = self.registry_promoter(prop.component)  # raises -> ledger untouched
            os.replace(tmp, self.ledger_path)
        except BaseException as exc:
            if os.path.exists(tmp):
                os.unlink(tmp)
            self._log({"event": "failed", "proposal_id": proposal_id, "error": f"{type(exc).__name__}: {exc}"})
            raise
        record = {
            "event": "promoted",
            "proposal_id": proposal_id,
            "component": prop.component,
            "weight": weight,
            "previous_weight": (previous or {}).get("weight"),
            "approvals": list(run.approvals),
            "registry": "updated" if self.registry_promoter is not None else "not requested",
            "evaluation": asdict(prop.evaluation),
        }
        self._log(record)
        return record | {"registry_result": registry_result}


def check_selection_bias(
    store: ExperimentStore,
    *,
    entrypoint: str,
    metric: str = "sharpe",
    min_dsr: float = 0.95,
) -> tuple[bool, dict[str, Any]]:
    """Run ``ml.validation.trials.trial_deflated_sharpe`` as a fail-closed promotion guard."""
    from ml.validation.selection_bias import Unmeasured
    from ml.validation.trials import trial_deflated_sharpe

    result = trial_deflated_sharpe(store, entrypoint=entrypoint, metric=metric)
    if isinstance(result, Unmeasured):
        return False, {"measured": False, "entrypoint": entrypoint, "reason": result.reason}
    dsr_val = float(result.dsr.probability)
    passed = math.isfinite(dsr_val) and dsr_val >= float(min_dsr)
    return passed, {
        "measured": True,
        "entrypoint": entrypoint,
        "dsr": round(dsr_val, 6),
        "min_dsr": float(min_dsr),
        "n_trials": result.n_trials,
        "reason": "ok" if passed else f"dsr {dsr_val:.4f} < {min_dsr:.4f}",
    }
