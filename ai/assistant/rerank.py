# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Feedback reranker for the retrieval assistant (audit WP-8).

Learns from the explicit 👍/correction feedback users leave on retrieval
answers (``POST /api/chat/feedback``) which retrieved section should be quoted
first, with the existing Bradley-Terry reward model
(`ml.label_efficiency.preference.fit_reward_model`).

What is stored, and what is not
-------------------------------
`record_shown` writes, per retrieval answer, the candidates' section keys and
their numeric features (`ai.assistant.retrieval.FEATURE_NAMES`) — no question
text, no answer text — keyed by the assistant output event id the feedback
route already uses. `record_label` appends the label. Both go to an
append-only JSONL file under ``data/lineage/`` (gitignored).

Pairs
-----
* ``helpful``: the shown (top) candidate is preferred over each other one.
* ``needs_correction``: the runner-up is preferred over the shown candidate.

Guarded
-------
`train` refuses (returns a report with ``usable=False``) when there are fewer
than `MIN_EVENTS` labelled events, and evaluates on a chronological held-out
tail it never trained on. The reranker is used only if its held-out MRR beats
the unranked (BM25) order — measured with `ai.evals.memory_eval.evaluate_memory`.
Otherwise the BM25 order stands, and the report says why.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

MIN_EVENTS = 40
HOLDOUT_FRACTION = 0.3
MIN_CANDIDATES = 2
REFRESH_EVERY = 10
_lock = threading.Lock()
_active: Reranker | None = None
_active_loaded = False
_last_labelled_count = 0
_last_report: TrainReport | None = None


def log_path() -> Path:
    default = Path(__file__).resolve().parents[2] / "data" / "lineage" / "assistant_rerank.jsonl"
    return Path(os.getenv("ASSISTANT_RERANK_LOG", str(default)))


# ── recording ────────────────────────────────────────────────────────────────


def _append(record: dict[str, Any], path: Path | None = None) -> None:
    path = path or log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")


def record_shown(event_id: str | None, message: str, *, path: Path | None = None) -> bool:
    """Store the candidates (keys + numeric features only) behind one answer."""
    if not event_id:
        return False
    try:
        from ai.assistant.retrieval import answer

        result = answer(message)
        if not result.answered or len(result.candidates) < MIN_CANDIDATES:
            return False
        _append(
            {
                "type": "shown",
                "event_id": str(event_id),
                "keys": [c.key for c in result.candidates],
                "features": [list(c.features) for c in result.candidates],
            },
            path,
        )
        return True
    except Exception as exc:  # learning is additive; it must never cost an answer
        logger.warning("rerank: candidates not recorded (%s)", type(exc).__name__)
        return False


def _enabled() -> bool:
    return os.getenv("ASSISTANT_RERANK_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


def maybe_refresh(path: Path | None = None) -> TrainReport | None:
    """Re-train the reranker when enough new labelled events have arrived."""
    global _active, _active_loaded, _last_labelled_count, _last_report
    if not _enabled():
        return None
    try:
        events = load_events(path)
        n = len(events)
        if n < MIN_EVENTS:
            return None
        with _lock:
            needs_refresh = (
                _last_report is None or _last_labelled_count < MIN_EVENTS or (n - _last_labelled_count) >= REFRESH_EVERY
            )
        if not needs_refresh:
            return _last_report
        report = train(events)
        with _lock:
            _last_report = report
            _last_labelled_count = n
            _active_loaded = True
            _active = report.reranker
        return report
    except Exception as exc:
        logger.warning("rerank: refresh failed (%s); existing state kept", type(exc).__name__)
        return None


def record_label(event_id: str, label: str, *, path: Path | None = None) -> None:
    if label not in {"helpful", "needs_correction"}:
        return
    try:
        _append({"type": "label", "event_id": str(event_id), "label": label}, path)
    except Exception as exc:
        logger.warning("rerank: label not recorded (%s)", type(exc).__name__)
        return
    maybe_refresh(path)


@dataclass(frozen=True)
class Event:
    event_id: str
    keys: tuple[str, ...]
    features: np.ndarray
    label: str

    @property
    def preferred(self) -> int:
        return 0 if self.label == "helpful" else 1


def load_events(path: Path | None = None) -> list[Event]:
    path = path or log_path()
    shown: dict[str, dict[str, Any]] = {}
    labels: dict[str, str] = {}
    order: list[str] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        eid = rec.get("event_id")
        if rec.get("type") == "shown" and eid not in shown:
            shown[eid] = rec
            order.append(eid)
        elif rec.get("type") == "label" and eid not in labels:
            labels[eid] = rec.get("label")  # first label wins; a re-click is not new evidence
    events = []
    for eid in order:
        rec, label = shown[eid], labels.get(eid)
        if label in {"helpful", "needs_correction"} and len(rec["keys"]) >= MIN_CANDIDATES:
            events.append(Event(eid, tuple(rec["keys"]), np.asarray(rec["features"], dtype=float), label))
    return events


# ── model ────────────────────────────────────────────────────────────────────


def pairs(events: list[Event]) -> tuple[np.ndarray, np.ndarray]:
    win, lose = [], []
    for ev in events:
        if ev.label == "helpful":
            for j in range(1, len(ev.keys)):
                win.append(ev.features[0])
                lose.append(ev.features[j])
        else:
            win.append(ev.features[1])
            lose.append(ev.features[0])
    return np.asarray(win), np.asarray(lose)


@dataclass
class Reranker:
    model: Any

    def order(self, features: np.ndarray) -> list[int]:
        scores = self.model.reward(np.asarray(features, dtype=float))
        # Stable: ties keep BM25 order.
        return sorted(range(len(scores)), key=lambda i: (-scores[i], i))

    def rerank(self, candidates: Any) -> list[Any]:
        cands = list(candidates)
        if len(cands) < MIN_CANDIDATES:
            return cands
        return [cands[i] for i in self.order(np.asarray([c.features for c in cands]))]


@dataclass
class TrainReport:
    usable: bool
    reason: str
    n_events: int
    n_train: int = 0
    n_holdout: int = 0
    baseline_mrr: float | None = None
    reranked_mrr: float | None = None
    baseline_recall_at_1: float | None = None
    reranked_recall_at_1: float | None = None
    reranker: Reranker | None = field(default=None, repr=False)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "reranker"}


def _evaluate(events: list[Event], order_fn: Any) -> tuple[float, float]:
    from ai.evals.memory_eval import Probe, evaluate_memory

    by_id = {ev.event_id: ev for ev in events}

    def search(query: str, k: int) -> list[str]:
        ev = by_id[query]
        return [ev.keys[i] for i in order_fn(ev)][:k]

    probes = [Probe(query=ev.event_id, expected_key=ev.keys[ev.preferred]) for ev in events]
    result = evaluate_memory(lambda *_: None, search, {}, probes, k=1)
    full = evaluate_memory(lambda *_: None, search, {}, probes, k=len(max(events, key=lambda e: len(e.keys)).keys))
    return full.mrr, result.recall_at_k


def train(events: list[Event] | None = None) -> TrainReport:
    from ml.label_efficiency.preference import fit_reward_model

    events = load_events() if events is None else events
    n = len(events)
    if n < MIN_EVENTS:
        return TrainReport(False, f"too little feedback: {n} labelled answers, need {MIN_EVENTS}", n)
    cut = int(round(n * (1 - HOLDOUT_FRACTION)))
    train_ev, hold = events[:cut], events[cut:]
    x_win, x_lose = pairs(train_ev)
    if len(x_win) == 0:
        return TrainReport(False, "no preference pairs in the training split", n)
    model = fit_reward_model(x_win, x_lose)
    reranker = Reranker(model)
    base_mrr, base_r1 = _evaluate(hold, lambda ev: list(range(len(ev.keys))))
    rr_mrr, rr_r1 = _evaluate(hold, lambda ev: reranker.order(ev.features))
    usable = rr_mrr > base_mrr
    reason = (
        "held-out MRR improves over the unranked order"
        if usable
        else "held-out MRR does not improve over the unranked order; BM25 order kept"
    )
    return TrainReport(
        usable, reason, n, len(train_ev), len(hold), base_mrr, rr_mrr, base_r1, rr_r1, reranker if usable else None
    )


def active_reranker() -> Reranker | None:
    """The reranker in use, trained once per process from the log, or None."""
    global _active, _active_loaded, _last_labelled_count, _last_report
    if not _enabled():
        return None
    if not _active_loaded:
        _active_loaded = True
        try:
            events = load_events()
            report = train(events)
            _last_report = report
            _last_labelled_count = len(events)
            _active = report.reranker
        except Exception as exc:
            logger.warning("rerank: training failed (%s); unranked order kept", type(exc).__name__)
            _active = None
    return _active


def reset() -> None:
    global _active, _active_loaded, _last_labelled_count, _last_report
    with _lock:
        _active, _active_loaded, _last_labelled_count, _last_report = None, False, 0, None


def status(path: Path | None = None) -> dict[str, Any]:
    enabled = _enabled()
    try:
        report = train(load_events(path))
    except Exception as exc:
        return {
            "enabled": enabled,
            "active": _active is not None,
            "labelled_events": 0,
            "min_events": MIN_EVENTS,
            "usable": False,
            "reason": f"unavailable ({type(exc).__name__})",
        }
    return {
        **report.as_dict(),
        "enabled": enabled,
        "active": _active is not None,
        "labelled_events": report.n_events,
        "min_events": MIN_EVENTS,
    }


__all__ = [
    "MIN_EVENTS",
    "REFRESH_EVERY",
    "Event",
    "Reranker",
    "TrainReport",
    "active_reranker",
    "load_events",
    "maybe_refresh",
    "pairs",
    "record_label",
    "record_shown",
    "reset",
    "status",
    "train",
]
