# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""§5: state uncertainty honestly — which means checking it.

A confidence is a claim about the future: "seven times in ten, this holds." The
only thing that makes it more than a mood is a record of how those claims turned
out, and this is that record.

## An unchecked confidence is reported as unchecked

Not as a low confidence, not as a caveat in small print — as `calibrated=False`
with the count of resolved predictions, which is usually zero. Reporting 62% as
though somebody had verified it is precisely the fake-precision failure §22
exists to stop, and it is more dangerous here than on a dashboard because a
figure attached to an argument gets sized against.

## Calibration annotates a confidence; it never rewrites one

The tempting move is to scale a known-overconfident agent's number down before
showing it. That is worse than the disease: the author put their name to 90%,
the reader sees 60%, and neither of them can explain the number on the screen.
So `assess` reports what was stated, what was observed, and the gap — and leaves
the stated figure exactly as its author wrote it.

## Twenty resolved predictions before it claims anything

Three right in a row is a coincidence. The threshold is a judgement, and the
honest thing is to make it explicit and report the sample size beside every
verdict, so a reader can disagree with the threshold rather than with a number
that hides it.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

#: Resolved predictions needed before a calibration verdict means anything.
MIN_SAMPLE = 20

#: How far the observed rate may sit from the stated one and still count as
#: calibrated. Ten points, because a tighter band would report noise.
TOLERANCE = 0.10

#: Predictions kept per agent in memory. A process running for weeks must not
#: hold every prediction it ever made.
MAX_HISTORY = 500

#: Predictions kept per agent in the shared database. The in-memory cap only
#: bounded one process's copy; nothing bounded the table, so `record()` grew it
#: one prediction at a time for the life of the deployment. Pruning keeps the
#: most recent rows per agent — a calibration rate only ever reads a band of
#: recent outcomes, so the oldest rows are the ones that stop mattering first.
MAX_PERSISTED_PER_AGENT = 2_000


@dataclass
class _Prediction:
    stated: float
    at: str
    correct: bool | None = None
    model_version: str | None = None
    feature_hash: str | None = None


@dataclass(frozen=True)
class CalibrationReport:
    agent: str
    #: What the author said. Returned unchanged, always.
    stated: float
    #: How often predictions in this band actually held, or None when unchecked.
    observed: float | None
    resolved: int
    calibrated: bool
    note: str
    meta: dict[str, Any] = field(default_factory=dict)


_LOCK = threading.Lock()
_HISTORY: dict[str, dict[str, _Prediction]] = {}
_SESSION_FACTORY: Any | None = None
_STORAGE_STATUS = "unconfigured"
_STORAGE_ERROR = ""


def configure_storage(session_factory: Any | None) -> None:
    """Configure the shared SQLAlchemy session factory used by calibration."""
    global _SESSION_FACTORY, _STORAGE_STATUS, _STORAGE_ERROR
    with _LOCK:
        _SESSION_FACTORY = session_factory
        _STORAGE_STATUS = "configured" if session_factory is not None else "unconfigured"
        _STORAGE_ERROR = ""


def _session_factory() -> Any | None:
    if _SESSION_FACTORY is not None:
        return _SESSION_FACTORY
    try:
        from core.app_state import app_state

        return getattr(app_state, "db_session_factory", None)
    except Exception:
        return None


def configure_from_database() -> bool:
    """Wire calibration to the application's shared session factory.

    Nothing called ``configure_storage`` at boot, so ``_SESSION_FACTORY`` stayed
    ``None`` and every deployment ran the calibration record in process memory —
    the stated confidences and their outcomes vanished on each restart, and
    ``/self/calibration`` reported an unchecked agent forever.

    Returns whether a factory was installed. Never raises: a calibration record
    is not worth failing a boot over, and the honest fallback (process-local,
    reported as such) is better than a server that does not start.
    """
    try:
        from database.connection import SessionLocal
    except Exception as exc:  # pragma: no cover - import-time environment issue
        with _LOCK:
            global _STORAGE_STATUS, _STORAGE_ERROR
            _STORAGE_STATUS, _STORAGE_ERROR = "unavailable", f"database import failed: {type(exc).__name__}: {exc}"
        return False
    if SessionLocal is None:  # pragma: no cover - defensive
        return False
    configure_storage(SessionLocal)
    return True


def storage_status() -> dict[str, Any]:
    """Where the calibration record lives, and whether that has been proven.

    ``configured`` is not ``available``: a factory installed at boot says
    nothing about whether a read or write has ever succeeded. ``scope`` follows
    the configured factory rather than the last operation's outcome, because a
    transient write failure does not move a shared table back into process
    memory — and reporting that it did would be the same mistake in the other
    direction.
    """
    with _LOCK:
        status, error = _STORAGE_STATUS, _STORAGE_ERROR
    shared = status in {"configured", "available"}
    return {
        "status": status,
        "scope": "shared_database" if shared else "process_local",
        #: True only after a real read or write has succeeded.
        "verified": status == "available",
        "error": error,
        "retention": {
            "per_agent_cap": MAX_PERSISTED_PER_AGENT,
            "in_memory_cap": MAX_HISTORY,
        },
    }


def _storage_error(exc: Exception) -> None:
    global _STORAGE_STATUS, _STORAGE_ERROR
    with _LOCK:
        _STORAGE_STATUS = "unavailable"
        _STORAGE_ERROR = f"{type(exc).__name__}: {exc}"


def _hydrate(agent: str) -> None:
    factory = _session_factory()
    if factory is None:
        return
    try:
        from database.models import CalibrationObservation

        with factory() as session:
            rows = session.query(CalibrationObservation).filter_by(agent=agent).all()
        with _LOCK:
            history = _HISTORY.setdefault(agent, {})
            for row in rows:
                history.setdefault(
                    row.prediction_key,
                    _Prediction(
                        stated=float(row.stated),
                        at=(row.predicted_at or row.created_at).isoformat(),
                        correct=row.correct,
                        model_version=getattr(row, "model_version", None),
                        feature_hash=getattr(row, "feature_hash", None),
                    ),
                )
            global _STORAGE_STATUS, _STORAGE_ERROR
            _STORAGE_STATUS, _STORAGE_ERROR = "available", ""
    except Exception as exc:
        _storage_error(exc)


def record(
    agent: str,
    *,
    key: str,
    stated: float,
    at: datetime | None = None,
    model_version: str | None = None,
    feature_hash: str | None = None,
) -> bool:
    """Note that `agent` claimed `stated` confidence about `key`.

    Returns False when this key is already recorded for this agent. Overwriting
    would let a second, luckier prediction replace the one that was actually
    made.

    `model_version` and `feature_hash` say which model the claim was about, and
    they are optional because not every caller has them. When they are absent the
    row records NULL, not a placeholder: a reading that pools two models is a
    reading about neither, and a stored "" would compare equal to the next "".
    """
    if not 0.0 <= stated <= 1.0:
        raise ValueError(f"confidence {stated} is not a probability")
    model_version = (model_version or "").strip() or None
    feature_hash = (feature_hash or "").strip() or None
    _hydrate(agent)
    timestamp = at or datetime.now(UTC)
    factory = _session_factory()
    if factory is not None:
        try:
            from database.models import CalibrationObservation

            with factory() as session:
                existing = (
                    session.query(CalibrationObservation).filter_by(agent=agent, prediction_key=key).one_or_none()
                )
                if existing is not None:
                    return False
                session.add(
                    CalibrationObservation(
                        agent=agent,
                        prediction_key=key,
                        stated=stated,
                        predicted_at=timestamp,
                        model_version=model_version,
                        feature_hash=feature_hash,
                    )
                )
                session.commit()
                _prune(agent, session=session, model=CalibrationObservation)
            global _STORAGE_STATUS, _STORAGE_ERROR
            with _LOCK:
                _STORAGE_STATUS, _STORAGE_ERROR = "available", ""
        except Exception as exc:
            _storage_error(exc)
            return False
    with _LOCK:
        agent_history = _HISTORY.setdefault(agent, {})
        if key in agent_history:
            return False
        agent_history[key] = _Prediction(
            stated=stated,
            at=timestamp.isoformat(),
            model_version=model_version,
            feature_hash=feature_hash,
        )
        if len(agent_history) > MAX_HISTORY:
            for stale in list(agent_history)[: len(agent_history) - MAX_HISTORY]:
                agent_history.pop(stale, None)
        return True


def _prune(agent: str, *, session: Any, model: Any, keep: int | None = None) -> int:
    """Delete all but the newest *keep* rows for *agent*. Returns rows removed.

    Ordering is by primary key rather than ``predicted_at``: a caller may pass an
    explicit timestamp, so wall-clock order is not the insertion order, and the
    id is the only strictly monotonic column here.
    """
    cap = MAX_PERSISTED_PER_AGENT if keep is None else int(keep)
    if cap < 0:
        raise ValueError("retention cap cannot be negative")
    keep_ids = [
        row[0] for row in session.query(model.id).filter_by(agent=agent).order_by(model.id.desc()).limit(cap).all()
    ]
    query = session.query(model).filter(model.agent == agent)
    if keep_ids:
        query = query.filter(model.id.notin_(keep_ids))
    removed = query.delete(synchronize_session=False)
    session.commit()
    return int(removed or 0)


def prune(agent: str, *, keep: int | None = None) -> int:
    """Apply the retention bound to one agent's stored observations.

    Exposed because the cap was previously enforced only on the in-memory copy:
    the table behind it had no bound at all, and an operator had no way to trim
    it without SQL. Returns 0 when no shared store is configured.
    """
    factory = _session_factory()
    if factory is None:
        return 0
    from database.models import CalibrationObservation

    with factory() as session:
        return _prune(agent, session=session, model=CalibrationObservation, keep=keep)


def resolve(agent: str, *, key: str, correct: bool) -> bool:
    """Record how a prediction turned out. False if there was nothing to resolve.

    A prediction resolves once. Resolving twice would let one outcome count
    twice toward an agent's apparent accuracy, and the second call is usually a
    retry rather than a second fact.
    """
    _hydrate(agent)
    factory = _session_factory()
    if factory is not None:
        try:
            from database.models import CalibrationObservation

            with factory() as session:
                prediction = (
                    session.query(CalibrationObservation).filter_by(agent=agent, prediction_key=key).one_or_none()
                )
                if prediction is None or prediction.correct is not None:
                    return False
                prediction.correct = correct
                prediction.resolved_at = datetime.now(UTC)
                session.commit()
            global _STORAGE_STATUS, _STORAGE_ERROR
            with _LOCK:
                _STORAGE_STATUS, _STORAGE_ERROR = "available", ""
        except Exception as exc:
            _storage_error(exc)
            return False
    with _LOCK:
        prediction = _HISTORY.get(agent, {}).get(key)
        if prediction is None or prediction.correct is not None:
            return False
        prediction.correct = correct
        return True


def assess(agent: str, *, stated: float) -> CalibrationReport:
    """How this agent's stated confidences have actually held up."""
    _hydrate(agent)
    with _LOCK:
        history = list(_HISTORY.get(agent, {}).values())

    # Only predictions in the same confidence band. An agent's accuracy at 90%
    # says nothing about its accuracy at 55%, and pooling them would hide both.
    band = [p for p in history if p.correct is not None and abs(p.stated - stated) <= TOLERANCE]
    resolved = len(band)
    # Which models this reading actually covers. A confidence band pooled across
    # two models is a rate about neither of them, and before the rows carried an
    # identity there was no way to see that from the report.
    models = sorted({p.model_version for p in band if p.model_version})
    mixed = len(models) > 1
    meta = {"storage": storage_status(), "models": models, "mixed_models": mixed}
    mixed_note = (
        f" These {resolved} prediction(s) came from {len(models)} different models "
        f"({', '.join(models)}): a rate pooled across models is not a calibration reading "
        "for any one of them."
        if mixed
        else ""
    )

    if resolved < MIN_SAMPLE:
        return CalibrationReport(
            agent=agent,
            stated=stated,
            observed=None,
            resolved=resolved,
            calibrated=False,
            note=(
                f"This confidence has not been checked: {resolved} resolved prediction(s) near "
                f"{stated:.0%} from {agent}, and {MIN_SAMPLE} are needed before a rate means anything. "
                "Read it as the author's judgement, not as a measured frequency." + mixed_note
            ),
            meta=meta,
        )

    observed = sum(1 for p in band if p.correct) / resolved
    gap = observed - stated

    if gap < -TOLERANCE:
        verdict = (
            f"{agent} is overconfident in this range: it said about {stated:.0%} and was right "
            f"{observed:.0%} of the time across {resolved} resolved predictions."
        )
    elif gap > TOLERANCE:
        verdict = (
            f"{agent} is underconfident in this range: it said about {stated:.0%} and was right "
            f"{observed:.0%} of the time across {resolved} resolved predictions."
        )
    else:
        verdict = (
            f"{agent} is well calibrated in this range: {observed:.0%} observed against {stated:.0%} "
            f"stated, over {resolved} resolved predictions."
        )

    return CalibrationReport(
        agent=agent,
        # Unchanged. The author's figure is the author's figure.
        stated=stated,
        observed=round(observed, 4),
        resolved=resolved,
        calibrated=True,
        note=verdict + mixed_note,
        meta=meta,
    )


def summary() -> dict[str, Any]:
    """Every agent's record, for the observability surface."""
    with _LOCK:
        return {
            agent: {
                "recorded": len(predictions),
                "resolved": sum(1 for p in predictions.values() if p.correct is not None),
                "correct": sum(1 for p in predictions.values() if p.correct),
            }
            for agent, predictions in _HISTORY.items()
        }


def gaps(*, min_resolved: int = 50, min_gap: float = 0.10) -> list[dict[str, Any]]:
    """Read-only. Every agent's confidence band where the hit rate and the stated figure
    differ by at least ``min_gap`` across at least ``min_resolved`` resolved predictions.

    Bands are 0.1 wide. This reads the in-memory history only; durable rows are loaded
    per agent by ``assess`` and are not enumerated here, so an agent that has not been
    assessed since start-up is not reported.
    """
    with _LOCK:
        snapshot = {agent: list(predictions.values()) for agent, predictions in _HISTORY.items()}
    flagged: list[dict[str, Any]] = []
    for agent, predictions in snapshot.items():
        bands: dict[float, list[bool]] = {}
        for p in predictions:
            if p.correct is None:
                continue
            bands.setdefault(round(p.stated, 1), []).append(bool(p.correct))
        for stated, outcomes in sorted(bands.items()):
            resolved = len(outcomes)
            if resolved < min_resolved:
                continue
            observed = sum(outcomes) / resolved
            gap = observed - stated
            if abs(gap) >= min_gap:
                flagged.append(
                    {
                        "agent": agent,
                        "stated": stated,
                        "observed": round(observed, 4),
                        "gap": round(gap, 4),
                        "resolved": resolved,
                    }
                )
    return flagged


def reset_for_testing() -> None:
    with _LOCK:
        _HISTORY.clear()


__all__ = [
    "MAX_HISTORY",
    "MIN_SAMPLE",
    "TOLERANCE",
    "CalibrationReport",
    "assess",
    "configure_from_database",
    "configure_storage",
    "prune",
    "record",
    "reset_for_testing",
    "resolve",
    "summary",
    "storage_status",
]
