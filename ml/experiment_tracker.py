"""Dependency-free experiment tracker for reproducible training runs.

A run is a manifest of everything needed to reproduce it (code revision,
dataset versions and hashes, feature set, hyperparameters, seed, interpreter)
plus what it produced (metrics, hashed artifacts).  Runs live in an
append-only, hash-chained JSONL store: a run is started once, finished once,
and approvals are further appended events.  Past lines are never rewritten, and
editing one breaks the chain, which fails closed on the next read.

This module is a ledger and a verdict.  `promotion_eligible` answers yes/no
with reasons; it never registers, activates or writes a model, and does not
touch `ml/saved_models`, `registry.json`, STALE_MODEL_BLOCK or the freshness
gate.  Eligibility here is necessary, never sufficient, for promotion.

Defaults to `data/lineage/experiments/runs.jsonl` (gitignored), never
`ml/saved_models/`.
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import re
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

UTC = timezone.utc
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
CODE_REVISION_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
DEFAULT_STORE_PATH = Path("data/lineage/experiments/runs.jsonl")
GENESIS = "0" * 64

PASS = "PASS"  # noqa: S105 - verdict label, not a credential
REGRESSION = "REGRESSION"
INSUFFICIENT = "INSUFFICIENT"

#: Approver identities that are not a human. Matched on the lowercased name.
_AUTOMATED_PREFIXES = ("agent", "claude", "bot", "ci", "system", "auto", "service")


class TrackerError(RuntimeError):
    """A write was refused or the store failed verification."""


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class DatasetRef:
    dataset_id: str
    sha256: str


@dataclass(frozen=True)
class Threshold:
    """How a metric may move against the baseline.

    `higher_is_better` sets the direction; `max_regression` is the absolute
    worsening tolerated (0.0 means any worsening is a regression).
    """

    higher_is_better: bool = True
    max_regression: float = 0.0


@dataclass(frozen=True)
class Verdict:
    verdict: str
    reasons: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return self.verdict == PASS


@dataclass(frozen=True)
class Eligibility:
    eligible: bool
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrainingRun:
    run_id: str
    author: str
    git_commit: str
    entrypoint: str
    datasets: tuple[DatasetRef, ...]
    feature_set_id: str
    hyperparameters: Mapping[str, Any]
    seed: int
    python_version: str
    hardware: str
    started_at: str
    parent_baseline_run_id: str | None = None
    finished_at: str | None = None
    metrics: Mapping[str, float] = field(default_factory=dict)
    artifacts: Mapping[str, str] = field(default_factory=dict)  # path -> sha256
    approvals: tuple[str, ...] = ()

    @property
    def finished(self) -> bool:
        return self.finished_at is not None


class ExperimentStore:
    """Append-only, hash-chained JSONL ledger of training runs."""

    def __init__(self, path: str | Path = DEFAULT_STORE_PATH, *, clock: Callable[[], datetime] = _now) -> None:
        self.path = Path(path)
        self._clock = clock

    # ---- reads -------------------------------------------------------
    def _records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out: list[dict[str, Any]] = []
        prev = GENESIS
        for n, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                body = {k: v for k, v in rec.items() if k != "record_sha256"}
                ok = rec.get("prev") == prev and rec.get("record_sha256") == _sha256_text(_canon(body))
            except (ValueError, AttributeError):
                ok = False
            if not ok:
                raise TrackerError(f"experiment store failed verification at line {n}")
            prev = rec["record_sha256"]
            out.append(rec)
        return out

    def get(self, run_id: str) -> TrainingRun:
        run = self._fold(self._records()).get(run_id)
        if run is None:
            raise TrackerError(f"unknown run_id {run_id!r}")
        return run

    def runs(self) -> list[TrainingRun]:
        return list(self._fold(self._records()).values())

    @staticmethod
    def _fold(records: Sequence[dict[str, Any]]) -> dict[str, TrainingRun]:
        runs: dict[str, TrainingRun] = {}
        for rec in records:
            rid = rec["run_id"]
            kind = rec["event"]
            if kind == "start":
                runs[rid] = TrainingRun(
                    run_id=rid,
                    author=rec["author"],
                    git_commit=rec["git_commit"],
                    entrypoint=rec["entrypoint"],
                    datasets=tuple(DatasetRef(d["dataset_id"], d["sha256"]) for d in rec["datasets"]),
                    feature_set_id=rec["feature_set_id"],
                    hyperparameters=rec["hyperparameters"],
                    seed=rec["seed"],
                    python_version=rec["python_version"],
                    hardware=rec["hardware"],
                    started_at=rec["at"],
                    parent_baseline_run_id=rec.get("parent_baseline_run_id"),
                )
            elif kind == "finish":
                runs[rid] = replace(
                    runs[rid], finished_at=rec["at"], metrics=rec["metrics"], artifacts=rec["artifacts"]
                )
            elif kind == "approve":
                runs[rid] = replace(runs[rid], approvals=runs[rid].approvals + (rec["approver"],))
        return runs

    # ---- writes ------------------------------------------------------
    def _append(self, event: dict[str, Any]) -> None:
        records = self._records()
        prev = records[-1]["record_sha256"] if records else GENESIS
        body = {**event, "prev": prev}
        rec = {**body, "record_sha256": _sha256_text(_canon(body))}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(_canon(rec) + "\n")

    def start_run(
        self,
        *,
        author: str,
        git_commit: str,
        entrypoint: str,
        datasets: Sequence[DatasetRef],
        feature_set_id: str,
        hyperparameters: Mapping[str, Any],
        seed: int,
        hardware: str = "unspecified",
        python_version: str | None = None,
        parent_baseline_run_id: str | None = None,
        run_id: str | None = None,
    ) -> str:
        """Record a run's manifest. `git_commit` is passed in, never shelled out."""
        if not author.strip():
            raise TrackerError("author is required")
        if not CODE_REVISION_RE.fullmatch(git_commit):
            raise TrackerError("git_commit must be a hex revision (7-64 chars)")
        if not entrypoint.strip() or not feature_set_id.strip():
            raise TrackerError("entrypoint and feature_set_id are required")
        for d in datasets:
            if not d.dataset_id.strip() or not SHA256_RE.fullmatch(d.sha256):
                raise TrackerError(f"dataset {d.dataset_id!r} needs an id and a lowercase sha256")
        rid = run_id or uuid.uuid4().hex
        existing = {r["run_id"] for r in self._records() if r["event"] == "start"}
        if rid in existing:
            raise TrackerError(f"run_id {rid!r} already exists")
        if parent_baseline_run_id is not None and parent_baseline_run_id not in existing:
            raise TrackerError(f"unknown baseline run {parent_baseline_run_id!r}")
        self._append(
            {
                "event": "start",
                "run_id": rid,
                "at": self._clock().isoformat(),
                "author": author,
                "git_commit": git_commit,
                "entrypoint": entrypoint,
                "datasets": [{"dataset_id": d.dataset_id, "sha256": d.sha256} for d in datasets],
                "feature_set_id": feature_set_id,
                "hyperparameters": dict(hyperparameters),
                "seed": seed,
                "python_version": python_version or platform.python_version(),
                "hardware": hardware,
                "parent_baseline_run_id": parent_baseline_run_id,
            }
        )
        return rid

    def finish_run(
        self, run_id: str, *, metrics: Mapping[str, float], artifact_paths: Sequence[str | Path] = ()
    ) -> TrainingRun:
        """Finish exactly once; artifacts are hashed here, from disk."""
        run = self.get(run_id)
        if run.finished:
            raise TrackerError(f"run {run_id!r} is already finished")
        clean: dict[str, float] = {}
        for name, value in metrics.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise TrackerError(f"metric {name!r} must be a finite number")
            clean[name] = float(value)
        hashed: dict[str, str] = {}
        for p in artifact_paths:
            path = Path(p)
            if not path.is_file():
                raise TrackerError(f"artifact {str(path)!r} does not exist")
            hashed[str(path)] = sha256_file(path)
        self._append(
            {
                "event": "finish",
                "run_id": run_id,
                "at": self._clock().isoformat(),
                "metrics": clean,
                "artifacts": hashed,
            }
        )
        return self.get(run_id)

    def approve(self, run_id: str, approver: str) -> None:
        """Record a human approval. Separation of duties is enforced at write."""
        run = self.get(run_id)
        reason = approver_problem(approver, run.author)
        if reason:
            raise TrackerError(reason)
        self._append({"event": "approve", "run_id": run_id, "at": self._clock().isoformat(), "approver": approver})


def approver_problem(approver: str, author: str) -> str | None:
    name = approver.strip().lower()
    if not name:
        return "approver is required"
    if name == author.strip().lower():
        return "approver must be distinct from the run author"
    if name.startswith(_AUTOMATED_PREFIXES):
        return "approver must be a human, not an automated identity"
    return None


def compare(run: TrainingRun, baseline: TrainingRun | None, thresholds: Mapping[str, Threshold]) -> Verdict:
    """PASS / REGRESSION / INSUFFICIENT.  Missing evidence is never PASS."""
    if baseline is None:
        return Verdict(INSUFFICIENT, ("no baseline run: cannot be promoted",))
    if not thresholds:
        return Verdict(INSUFFICIENT, ("no thresholds supplied",))
    insufficient: list[str] = []
    if not run.finished:
        insufficient.append("run is not finished")
    if not baseline.finished:
        insufficient.append("baseline run is not finished")
    if run.run_id == baseline.run_id:
        insufficient.append("a run cannot be its own baseline")
    if {(d.dataset_id, d.sha256) for d in run.datasets} != {(d.dataset_id, d.sha256) for d in baseline.datasets}:
        insufficient.append("run and baseline used different dataset versions")
    regressions: list[str] = []
    for name, th in sorted(thresholds.items()):
        if name not in run.metrics or name not in baseline.metrics:
            insufficient.append(f"metric {name!r} missing from run or baseline")
            continue
        delta = run.metrics[name] - baseline.metrics[name]
        worsening = -delta if th.higher_is_better else delta
        if worsening > th.max_regression:
            regressions.append(
                f"{name} worsened by {worsening:.6g} (run {run.metrics[name]:.6g} vs baseline "
                f"{baseline.metrics[name]:.6g}, tolerance {th.max_regression:.6g})"
            )
    if regressions:
        return Verdict(REGRESSION, tuple(regressions + insufficient))
    if insufficient:
        return Verdict(INSUFFICIENT, tuple(insufficient))
    return Verdict(PASS, ())


def promotion_eligible(run: TrainingRun, store: ExperimentStore, thresholds: Mapping[str, Threshold]) -> Eligibility:
    """Yes/no with reasons.  Registers and activates nothing."""
    reasons: list[str] = []
    if not run.finished:
        reasons.append("run is not finished")
    if not run.datasets:
        reasons.append("no dataset versions recorded")
    if not run.artifacts:
        reasons.append("no artifacts recorded")
    for path, digest in run.artifacts.items():
        if not SHA256_RE.fullmatch(digest or ""):
            reasons.append(f"artifact {path} is not hashed")
            continue
        try:
            actual = sha256_file(path)
        except OSError:
            reasons.append(f"artifact {path} is missing")
            continue
        if actual != digest:
            reasons.append(f"artifact {path} hash mismatch (recorded {digest[:12]}, on disk {actual[:12]})")
    baseline: TrainingRun | None = None
    if run.parent_baseline_run_id:
        try:
            baseline = store.get(run.parent_baseline_run_id)
        except TrackerError:
            reasons.append("baseline run not found in store")
    verdict = compare(run, baseline, thresholds)
    if not verdict.passed:
        reasons.append(f"baseline comparison {verdict.verdict}")
        reasons.extend(verdict.reasons)
    if not any(approver_problem(a, run.author) is None for a in run.approvals):
        reasons.append("no explicit human approver distinct from the run author")
    return Eligibility(not reasons, tuple(reasons))
