"""Read-only forward log for the frozen GBPUSD C1 specification.

Spec: ``docs/ai/research/QUANT_RESEARCH_2026-11-30_C1.md``. This module records, for each UTC day
from ``FORWARD_START``, the frozen model's P(up) and later that day's realised outcome, in an
append-only hash-chained JSONL file under ``data/lineage/`` (gitignored). It places no order,
registers nothing and imports nothing from execution, risk or brokers (an AST test checks it).

It reads only bars dated on or after ``FORWARD_START`` (2026-12-01): forward history is built
from new data, never from the protected 2024-07-10+ split. Whether bars after today count as
outside that split is the owner's call; this module assumes they do and says so.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:  # POSIX
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - Windows
    _fcntl = None  # type: ignore[assignment]
try:  # Windows
    import msvcrt as _msvcrt
except ImportError:
    _msvcrt = None  # type: ignore[assignment]

FORWARD_START = dt.date(2026, 12, 1)
DEFAULT_LOG = Path("data/lineage/forward/gbpusd_c1.jsonl")
GENESIS = "0" * 64
SPEC_DOC = "docs/ai/research/QUANT_RESEARCH_2026-11-30_C1.md"
FEATURES = (
    "h1_ret1",
    "h1_ret4",
    "ret_1",
    "lrv_d",
    "lrv_w",
    "range_d",
    "close_loc",
    "gsr_d1",
    "gsr_d5",
    "y2_d1",
    "y2_d5",
    "y10_d1",
    "y10_d5",
    "slope_d1",
    "slope_d5",
    "real10_d1",
    "real10_d5",
    "be10_d1",
    "be10_d5",
    "cot_net",
    "cot_d1",
    "cot_d4",
    "cot_missing",
)


class ForwardLogError(RuntimeError):
    """The forward log cannot be trusted or extended as asked."""


def _canon(v: Any) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"), default=str)


def _hash(rec: dict[str, Any]) -> str:
    return hashlib.sha256(_canon({k: v for k, v in rec.items() if k != "hash"}).encode()).hexdigest()


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def verify(path: str | Path) -> list[str]:
    problems, prev = [], GENESIS
    for i, r in enumerate(_read(Path(path))):
        if r.get("seq") != i:
            problems.append(f"record {i}: seq out of order")
        if r.get("prev") != prev:
            problems.append(f"record {i}: prev hash mismatch")
        if r.get("hash") != _hash(r):
            problems.append(f"record {i}: content does not match its hash")
        prev = r.get("hash", "")
    return problems


_THREAD_LOCKS: dict[str, threading.Lock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


@contextmanager
def _log_lock(path: Path, *, timeout_s: float = 30.0) -> Iterator[None]:
    """Exclusive lock across threads and processes for one forward log.

    The "already recorded" checks, the chain verification and the append are one
    read-modify-write: without this, two writers both pass the check and both write
    the same ``seq``, forking the chain. Raises ``TimeoutError`` rather than
    proceeding unlocked.
    """
    lock_path = path.with_name(path.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _THREAD_LOCKS_GUARD:
        tlock = _THREAD_LOCKS.setdefault(str(lock_path), threading.Lock())
    if not tlock.acquire(timeout=timeout_s):
        raise TimeoutError(f"timed out waiting for {lock_path.name}")
    try:
        if _fcntl is not None:
            with lock_path.open("a+b") as handle:
                _fcntl.flock(handle.fileno(), _fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    _fcntl.flock(handle.fileno(), _fcntl.LOCK_UN)
            return
        if _msvcrt is not None:  # pragma: no cover - Windows
            # msvcrt.locking is released by the OS when the process exits, so a stopped
            # recorder cannot leave the log locked the way a marker file would.
            with lock_path.open("a+b") as handle:
                deadline = time.monotonic() + timeout_s
                while True:
                    try:
                        handle.seek(0)
                        _msvcrt.locking(handle.fileno(), _msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() > deadline:
                            raise TimeoutError(f"timed out waiting for {lock_path.name}") from None
                        time.sleep(0.01)
                try:
                    yield
                finally:
                    handle.seek(0)
                    _msvcrt.locking(handle.fileno(), _msvcrt.LK_UNLCK, 1)
            return
        # Neither flock nor msvcrt exists: refuse rather than write unlocked, and rather than
        # use a marker file that a killed process would leave behind.
        raise RuntimeError("no inter-process file lock is available on this platform")  # pragma: no cover
    finally:
        tlock.release()


def _append(path: Path, body: dict[str, Any]) -> dict[str, Any]:
    problems = verify(path)
    if problems:
        raise ForwardLogError("refusing to extend a broken forward log: " + "; ".join(problems))
    recs = _read(path)
    rec = {
        "seq": len(recs),
        "prev": recs[-1]["hash"] if recs else GENESIS,
        **body,
        "recorded_at": datetime.now(UTC).isoformat(),
    }
    rec["hash"] = _hash(rec)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec


def _check_day(day: dt.date) -> None:
    if day < FORWARD_START:
        raise ForwardLogError(f"{day} is before FORWARD_START {FORWARD_START}; the forward log holds new data only")


def record_prediction(
    path: str | Path, day: dt.date, p_up: float, *, model_sha256: str, features: dict[str, float]
) -> dict:
    """The prediction for the move from ``day``'s close to the next close. Once per day."""
    p = Path(path)
    _check_day(day)
    if not 0.0 <= float(p_up) <= 1.0:
        raise ForwardLogError(f"p_up {p_up!r} is not a probability")
    if set(features) != set(FEATURES):
        raise ForwardLogError("feature set differs from the frozen C1 specification")
    with _log_lock(p):
        if any(r["kind"] == "prediction" and r["day"] == day.isoformat() for r in _read(p)):
            raise ForwardLogError(f"a prediction for {day} is already recorded; it is never overwritten")
        return _append(
            p,
            {
                "kind": "prediction",
                "day": day.isoformat(),
                "p_up": float(p_up),
                "model_sha256": model_sha256,
                "spec": SPEC_DOC,
                "features": {k: float(features[k]) for k in FEATURES},
            },
        )


def record_outcome(path: str | Path, day: dt.date, close_t: float, close_next: float) -> dict:
    """The realised outcome for ``day``'s prediction, recorded only after it exists."""
    p = Path(path)
    _check_day(day)
    with _log_lock(p):
        recs = _read(p)
        if not any(r["kind"] == "prediction" and r["day"] == day.isoformat() for r in recs):
            raise ForwardLogError(f"no prediction for {day}: an outcome is never recorded without one")
        if any(r["kind"] == "outcome" and r["day"] == day.isoformat() for r in recs):
            raise ForwardLogError(f"the outcome for {day} is already recorded")
        return _append(
            p,
            {
                "kind": "outcome",
                "day": day.isoformat(),
                "close_t": float(close_t),
                "close_next": float(close_next),
                "up": int(close_next > close_t),
            },
        )


def summary(path: str | Path) -> dict[str, Any]:
    """Paired predictions and outcomes so far. No pass/fail: scoring uses the unchanged gates."""
    recs = _read(Path(path))
    pred = {r["day"]: r["p_up"] for r in recs if r["kind"] == "prediction"}
    out = {r["day"]: r["up"] for r in recs if r["kind"] == "outcome"}
    paired = [(pred[d], out[d]) for d in sorted(out) if d in pred]
    hits = [int((p >= 0.5) == bool(u)) for p, u in paired]
    return {
        "predictions": len(pred),
        "outcomes": len(out),
        "paired": len(paired),
        "accuracy": (sum(hits) / len(hits)) if hits else None,
        "chain_ok": not verify(path),
    }


__all__ = [
    "DEFAULT_LOG",
    "FEATURES",
    "FORWARD_START",
    "ForwardLogError",
    "record_outcome",
    "record_prediction",
    "summary",
    "verify",
]
