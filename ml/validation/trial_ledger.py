"""Gate M's trial ledger: append-only, hash-chained, committed to the repository.

Owner decisions 2026-11-30. The DSR's N must come from a durable,
tamper-evident record that CI can read, so it lives in git rather than under
the gitignored ``data/lineage``. Every Gate M A/B run appends to it, and a
trial is counted ONCE per configuration hash, so identical reruns can neither
inflate N nor shrink the spread of trial Sharpes.

Each line is a JSON record ``{seq, prev, config_hash, config, metrics, at, hash}``
where ``hash = sha256(canonical record without hash)`` and ``prev`` is the
previous record's hash (``"0"*64`` for the first). Editing, deleting or
reordering a line breaks the chain; a broken chain is Unmeasured, never a pass.
Like ``scripts/local_ci.py``'s INDEX, a hash chain detects edits but does not
authenticate the writer.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ml.validation.selection_bias import Unmeasured, deflated_sharpe_from_moments
from ml.validation.trials import TrialDSR

DEFAULT_LEDGER = Path("docs/audit/evidence/gate_m_trials.jsonl")
GENESIS = "0" * 64
_REQUIRED = ("sharpe", "n_obs", "skew", "kurtosis")


class LedgerError(RuntimeError):
    """The ledger cannot be trusted or extended."""


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def config_hash(config: dict[str, Any]) -> str:
    return hashlib.sha256(_canon(config).encode()).hexdigest()


def _record_hash(rec: dict[str, Any]) -> str:
    body = {k: v for k, v in rec.items() if k != "hash"}
    return hashlib.sha256(_canon(body).encode()).hexdigest()


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def verify(path: str | Path) -> list[str]:
    """Return every chain problem; an empty list means the chain verifies."""
    problems: list[str] = []
    try:
        records = _read(Path(path))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"unreadable ledger: {exc}"]
    prev = GENESIS
    for i, rec in enumerate(records):
        if rec.get("seq") != i:
            problems.append(f"record {i}: seq {rec.get('seq')!r} out of order")
        if rec.get("prev") != prev:
            problems.append(f"record {i}: prev hash does not match the record before it")
        if rec.get("hash") != _record_hash(rec):
            problems.append(f"record {i}: content does not match its hash")
        prev = rec.get("hash", "")
    return problems


def append(path: str | Path, config: dict[str, Any], metrics: dict[str, float]) -> bool:
    """Append a trial. Returns False when this configuration is already recorded."""
    p = Path(path)
    problems = verify(p)
    if problems:
        raise LedgerError("refusing to extend a broken trial ledger: " + "; ".join(problems))
    for k in _REQUIRED:
        v = metrics.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise LedgerError(f"metric {k!r} must be a finite number")
    records = _read(p)
    chash = config_hash(config)
    if any(r["config_hash"] == chash for r in records):
        return False
    rec: dict[str, Any] = {
        "seq": len(records),
        "prev": records[-1]["hash"] if records else GENESIS,
        "config_hash": chash,
        "config": config,
        "metrics": {k: float(metrics[k]) for k in _REQUIRED},
        "at": datetime.now(UTC).isoformat(),
    }
    rec["hash"] = _record_hash(rec)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")
    return True


def distinct_trials(path: str | Path) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for rec in _read(Path(path)):
        seen.setdefault(rec["config_hash"], rec)
    return list(seen.values())


def ledger_dsr(path: str | Path) -> TrialDSR | Unmeasured:
    """DSR of the best distinct trial, deflated by every distinct trial."""
    problems = verify(path)
    if problems:
        return Unmeasured("trial ledger chain is broken: " + "; ".join(problems))
    trials = distinct_trials(path)
    if len(trials) < 2:
        return Unmeasured(f"{len(trials)} distinct trial(s) in the ledger; need two")
    srs = [float(t["metrics"]["sharpe"]) for t in trials]
    mean = sum(srs) / len(srs)
    var = sum((s - mean) ** 2 for s in srs) / (len(srs) - 1)
    best_i = max(range(len(trials)), key=lambda i: srs[i])
    best = trials[best_i]["metrics"]
    out = deflated_sharpe_from_moments(
        sharpe=srs[best_i],
        n_obs=int(best["n_obs"]),
        skew=float(best["skew"]),
        kurtosis=float(best["kurtosis"]),
        n_trials=len(trials),
        trial_sharpe_variance=var,
    )
    if isinstance(out, Unmeasured):
        return out
    return TrialDSR(
        out.value, trials[best_i]["config_hash"], srs[best_i], len(trials), var, tuple(t["config_hash"] for t in trials)
    )


__all__ = ["DEFAULT_LEDGER", "LedgerError", "append", "config_hash", "distinct_trials", "ledger_dsr", "verify"]
