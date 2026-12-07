# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Per-consumer training datasets from verified outcomes (WP-3).

This is where components learn from each other: every consumer's dataset is
built from outcomes a verifier (not the producer) resolved, and the ML
direction and RL views carry the OTHER components' P(up) at the same decision
time as features (``peer:<component>``). Weights are never shared; only
verified labels and contemporaneous peer outputs.

Splits are chronological and purged: the holdout is the most recent fraction,
and a training row survives only if its horizon ended strictly before the
holdout's first decision minus the embargo, so no training label overlaps the
holdout period. Every split is content-hashed.

Consumers: ``ml_direction``, ``rl_policy``, ``ensemble_weighting`` (the
``ml.component_skill`` view: one P(up) column per component) and
``assistant_rerank`` (Bradley-Terry pairs from verified feedback).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from ml.canonical_json import sha256_json


class ResolvedOutcome(Protocol):
    """The fields of ``ai.learning.outcomes.ResolvedOutcome`` this module reads.

    ``ml`` may not import ``ai``; the real dataclass satisfies this structurally.
    """

    tenant_id: str
    decision_id: str
    producer: str
    verifier: str
    component_name: str
    component_kind: str
    symbol: str
    decided_at: datetime
    horizon_end: datetime
    p_up: float | None
    features: Mapping[str, float]
    label: str


CONSUMERS = ("ml_direction", "rl_policy", "ensemble_weighting", "assistant_rerank")


class DatasetError(ValueError):
    pass


@dataclass(frozen=True)
class Row:
    """One example. ``available_at`` = when its label became known (horizon end)."""

    example_id: str
    decided_at: datetime
    available_at: datetime
    features: Mapping[str, float]
    target: float
    meta: Mapping[str, Any] = field(default_factory=dict)

    def canonical(self) -> list[Any]:
        return [
            self.example_id,
            self.decided_at.isoformat(),
            self.available_at.isoformat(),
            sorted(self.features.items()),
            self.target,
        ]


@dataclass(frozen=True)
class LoopDataset:
    consumer: str
    tenant_id: str
    feature_names: tuple[str, ...]
    train: tuple[Row, ...]
    holdout: tuple[Row, ...]
    embargo: timedelta
    train_sha256: str
    holdout_sha256: str
    purged: int

    @property
    def dataset_id(self) -> str:
        return f"loop:{self.consumer}:{self.tenant_id}"

    @property
    def sha256(self) -> str:
        return sha256_json(
            [self.consumer, self.tenant_id, list(self.feature_names), self.train_sha256, self.holdout_sha256]
        )

    def overlap(self) -> list[str]:
        """Reasons the split leaks; empty when it is clean."""
        problems: list[str] = []
        ids = {r.example_id for r in self.train} & {r.example_id for r in self.holdout}
        if ids:
            problems.append(f"{len(ids)} example ids are in both train and holdout")
        if self.train and self.holdout:
            first_holdout = min(r.decided_at for r in self.holdout)
            late = [r for r in self.train if r.available_at >= first_holdout - self.embargo]
            if late:
                problems.append(f"{len(late)} training labels became known inside the holdout/embargo window")
        if sha256_json([r.canonical() for r in self.train]) != self.train_sha256:
            problems.append("train content hash mismatch")
        if sha256_json([r.canonical() for r in self.holdout]) != self.holdout_sha256:
            problems.append("holdout content hash mismatch")
        return problems

    def manifest(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "sha256": self.sha256,
            "consumer": self.consumer,
            "tenant_id": self.tenant_id,
            "feature_names": list(self.feature_names),
            "n_train": len(self.train),
            "n_holdout": len(self.holdout),
            "purged": self.purged,
            "embargo_s": self.embargo.total_seconds(),
            "train_sha256": self.train_sha256,
            "holdout_sha256": self.holdout_sha256,
        }


def purged_split(
    rows: Sequence[Row],
    *,
    consumer: str,
    tenant_id: str,
    holdout_fraction: float = 0.3,
    embargo: timedelta = timedelta(0),
) -> LoopDataset:
    if consumer not in CONSUMERS:
        raise DatasetError(f"unknown consumer {consumer!r}")
    if not 0.0 < holdout_fraction < 1.0:
        raise DatasetError("holdout_fraction must be in (0, 1)")
    ordered = sorted(rows, key=lambda r: (r.decided_at, r.example_id))
    if len(ordered) < 4:
        raise DatasetError(f"need at least 4 rows to split, have {len(ordered)}")
    cut = max(1, int(round(len(ordered) * (1.0 - holdout_fraction))))
    holdout = ordered[cut:]
    if not holdout:
        raise DatasetError("holdout is empty")
    holdout_start = holdout[0].decided_at
    # Rows decided at the same instant as the holdout start belong to the holdout.
    holdout = [r for r in ordered if r.decided_at >= holdout_start]
    candidates = [r for r in ordered if r.decided_at < holdout_start]
    train = [r for r in candidates if r.available_at < holdout_start - embargo]
    names = sorted({k for r in ordered for k in r.features})
    ds = LoopDataset(
        consumer=consumer,
        tenant_id=tenant_id,
        feature_names=tuple(names),
        train=tuple(train),
        holdout=tuple(holdout),
        embargo=embargo,
        train_sha256=sha256_json([r.canonical() for r in train]),
        holdout_sha256=sha256_json([r.canonical() for r in holdout]),
        purged=len(candidates) - len(train),
    )
    problems = ds.overlap()
    if problems:  # pragma: no cover - construction guarantees this
        raise DatasetError("; ".join(problems))
    return ds


def _scoped(outcomes: Iterable[ResolvedOutcome], tenant_id: str) -> list[ResolvedOutcome]:
    if not tenant_id.strip():
        raise DatasetError("tenant_id is required")
    picked = []
    for o in outcomes:
        if o.tenant_id != tenant_id:
            continue
        if o.verifier.strip().lower() == o.producer.strip().lower():
            raise DatasetError(f"outcome {o.decision_id!r} was verified by its own producer")
        picked.append(o)
    return picked


def _peers(outcomes: Sequence[ResolvedOutcome]) -> dict[tuple[str, datetime], dict[str, float]]:
    """P(up) of every component at each (symbol, decided_at): known at decision time."""
    table: dict[tuple[str, datetime], dict[str, float]] = defaultdict(dict)
    for o in outcomes:
        if o.p_up is not None:
            table[(o.symbol, o.decided_at)][o.component_name] = float(o.p_up)
    return table


def _with_peers(o: ResolvedOutcome, peers: Mapping[tuple[str, datetime], Mapping[str, float]]) -> dict[str, float]:
    feats = dict(o.features)
    for name, p in peers.get((o.symbol, o.decided_at), {}).items():
        if name != o.component_name:
            feats[f"peer:{name}"] = p
    return feats


def build_direction_dataset(
    outcomes: Iterable[ResolvedOutcome],
    *,
    tenant_id: str,
    component: str,
    holdout_fraction: float = 0.3,
    embargo: timedelta = timedelta(0),
) -> LoopDataset:
    """Target 1.0 if the market went up after the component's decision."""
    scoped = _scoped(outcomes, tenant_id)
    peers = _peers(scoped)
    rows = [
        Row(
            o.decision_id,
            o.decided_at,
            o.horizon_end,
            _with_peers(o, peers),
            1.0 if o.label == "up" else 0.0,
            {"symbol": o.symbol},
        )
        for o in scoped
        if o.component_name == component and o.label != "flat"
    ]
    return purged_split(
        rows, consumer="ml_direction", tenant_id=tenant_id, holdout_fraction=holdout_fraction, embargo=embargo
    )


def build_rl_dataset(
    outcomes: Iterable[ResolvedOutcome],
    *,
    tenant_id: str,
    component: str,
    cost: float = 0.0,
    holdout_fraction: float = 0.3,
    embargo: timedelta = timedelta(0),
) -> LoopDataset:
    """Target = verified reward: direction * forward_return - cost (0 when abstained)."""
    scoped = _scoped(outcomes, tenant_id)
    peers = _peers(scoped)
    rows = []
    for o in scoped:
        if o.component_name != component:
            continue
        reward = 0.0 if o.direction == 0 else o.direction * o.forward_return - cost
        rows.append(
            Row(o.decision_id, o.decided_at, o.horizon_end, _with_peers(o, peers), reward, {"action": o.direction})
        )
    return purged_split(
        rows, consumer="rl_policy", tenant_id=tenant_id, holdout_fraction=holdout_fraction, embargo=embargo
    )


def build_ensemble_dataset(
    outcomes: Iterable[ResolvedOutcome],
    *,
    tenant_id: str,
    holdout_fraction: float = 0.3,
    embargo: timedelta = timedelta(0),
) -> LoopDataset:
    """One row per (symbol, decided_at): every component's P(up) as a column, target = up."""
    scoped = _scoped(outcomes, tenant_id)
    groups: dict[tuple[str, datetime], list[ResolvedOutcome]] = defaultdict(list)
    for o in scoped:
        if o.p_up is not None and o.label != "flat":
            groups[(o.symbol, o.decided_at)].append(o)
    rows = []
    for (symbol, at), items in groups.items():
        labels = {o.label for o in items}
        if len(labels) != 1:
            continue  # different horizons disagree; not one target
        end = max(o.horizon_end for o in items)
        rows.append(
            Row(
                sha256_json([symbol, at.isoformat()])[:24],
                at,
                end,
                {o.component_name: float(o.p_up) for o in items},  # type: ignore[arg-type]
                1.0 if labels == {"up"} else 0.0,
                {"symbol": symbol},
            )
        )
    return purged_split(
        rows, consumer="ensemble_weighting", tenant_id=tenant_id, holdout_fraction=holdout_fraction, embargo=embargo
    )


@dataclass(frozen=True)
class AssistantFeedback:
    tenant_id: str
    query_id: str
    chosen: str
    rejected: str
    producer: str  # the assistant/ranker that showed the results
    verifier: str  # the person who judged them
    at: datetime


def build_assistant_pairs(
    feedback: Iterable[AssistantFeedback], *, tenant_id: str, holdout_fraction: float = 0.3
) -> LoopDataset:
    """Bradley-Terry pairs (chosen beats rejected) from feedback a human, not the producer, gave."""
    rows = []
    for f in feedback:
        if f.tenant_id != tenant_id:
            continue
        if f.verifier.strip().lower() == f.producer.strip().lower():
            raise DatasetError(f"feedback {f.query_id!r} was judged by its own producer")
        if f.chosen == f.rejected:
            continue
        rows.append(
            Row(
                sha256_json([f.query_id, f.chosen, f.rejected])[:24],
                f.at,
                f.at,
                {},
                1.0,
                {"chosen": f.chosen, "rejected": f.rejected},
            )
        )
    return purged_split(rows, consumer="assistant_rerank", tenant_id=tenant_id, holdout_fraction=holdout_fraction)
