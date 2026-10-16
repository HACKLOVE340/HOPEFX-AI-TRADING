# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read-only runtime status for the three model surfaces, as *one* implementation each.

Why this module exists
---------------------
`ml/` (the model), `core/signal_engine.py` (the signal pipeline) and `ml/rl_agent`
(the RL agent) were each readable from a different HTTP route, and from nowhere
else. The AI core — the department directory, the permission registry and the
tool bus — had **no signal, model, RL or inference action at all**: `grep` for
one in `ai/departments/` returned nothing, so an agent that could backtest a
strategy could not say whether a model was loaded, whether the signal engine was
running, or whether an RL agent had ever produced a checkpoint. The owner's ask
was to make signal generation, ML, RL and the AI core work as ONE, and the part
that was missing was not intelligence — it was that the intelligence had no door.

The door is built by *delegating*, never by re-deriving. The obvious shortcut —
have each department handler assemble its own status dict from the same files and
keys — is exactly the defect shape this audit keeps finding (F-50/F-189: one rule
written twice, drifting). So the compositions that must be shared are *moved*
here and both surfaces call them:

* `rl_runtime_status()` — the body of `GET /api/ml/rl/status`, verbatim, with the
  route now a two-line delegate. This was the only place in the repository that
  read the `rl:agent:status` key or inventoried `ml/saved_models/rl`, so leaving
  it in `api/ml.py` would have meant an AI-core handler that had to reimplement it
  or import a route module.
* `production_model_status()` — `get_inference_engine().health()`, which is the
  source `GET /api/ml/health` *prefers* for every field that matters
  (`model_available`, `oos_accuracy`, `model_version`, `predict_count`,
  `fallback_rate`, thresholds, pipeline). The route enriches it for operators
  (saved-model metadata fallback, live trade stats from the database); the
  handler does not need to duplicate any of that to answer truthfully.
* `signal_runtime_status()` — `core.signal_engine.get_signal_engine_status()`,
  already the single read shared by `api/admin.py`, `api/signals.py` and
  `ml/__init__.py`. This module is a pass-through, and says so rather than
  inventing a second shape for the same data.

Every function here is **synchronous and side-effect free**. They read; they do
not train, predict, promote or write. That is what lets the tool bus treat them as
`READ_ONLY` without weakening the approval gates it exists to enforce: a status
call cannot place an order, retrain a model or flip a flag. Where a backend is
missing the caller gets an exception or an `unavailable` marker from the
department handler — never a plausible-looking number.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _relative_model_dir(path: str | Path) -> str:
    """Render a model directory for display without leaking the server layout.

    Moved here from `api/ml.py` when the RL inventory moved, because this is the
    display rule for a model directory wherever it is listed. It emitted the
    resolved server path (`/home/<user>/HOPEFX-AI-TRADING/ml/saved_models/rl`)
    before this, which tells a caller the deployment account name, the install
    root and the directory layout — free reconnaissance in an API response, and
    of no use to the UI, which only labels the inventory table with it.
    """
    try:
        return Path(path).resolve().relative_to(Path(__file__).resolve().parents[1]).as_posix()
    except (ValueError, OSError):
        # Outside the repo (a mounted volume, say) — name the leaf only.
        return Path(path).name


def rl_runtime_status() -> dict[str, Any]:
    """RL agent runtime state and saved-checkpoint inventory.

    The composition is unchanged from `GET /api/ml/rl/status`, which is the point:
    the status the AI core reports and the status the ML page shows are the same
    numbers from the same two sources (checkpoint files on disk, and the
    `rl:agent:status` key the agent writes while it runs).

    `status` falls through three states and each is named: `idle` when
    checkpoints exist but no agent is reporting, `no_model` when the directory is
    empty, and whatever the live agent last wrote otherwise. An empty directory
    is a real answer — "nothing has ever been trained here" — and it is distinct
    from a Redis outage, which leaves the same `no_model`.
    """
    from ml.rl_agent import _MODEL_DIR

    models: list[dict[str, Any]] = []
    latest_mtime: float = 0.0
    latest_version = "1.0"
    if Path(_MODEL_DIR).is_dir():
        for fname in sorted(os.listdir(_MODEL_DIR)):
            if fname.endswith(".zip"):
                fpath = Path(_MODEL_DIR) / fname
                mtime = os.path.getmtime(fpath)
                models.append(
                    {
                        "name": fname,
                        "size_kb": round(os.path.getsize(fpath) / 1024, 1),
                        "modified": mtime,
                    }
                )
                if mtime > latest_mtime:
                    latest_mtime = mtime
                    # Derive a version string from the filename stem if possible
                    # e.g. hopefx_ppo_v2.zip -> "2.0"
                    stem = Path(fname).stem
                    parts = stem.rsplit("_v", 1)
                    latest_version = f"{parts[-1]}.0" if len(parts) == 2 else "1.0"

    # ── Live agent state from Redis ───────────────────────────────────────────
    agent_state: dict = {}
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.get("rl:agent:status")
            if raw:
                agent_state = json.loads(raw)
    except Exception:  # nosec B110 — Redis optional  # noqa: S110
        pass

    # ── Build response with guaranteed fields ─────────────────────────────────
    now_iso = datetime.now(UTC).isoformat()
    last_updated = agent_state.get(
        "last_updated",
        datetime.fromtimestamp(latest_mtime, tz=UTC).isoformat() if latest_mtime else now_iso,
    )

    return {
        # Fields required by the frontend RLStatus interface
        "status": agent_state.get("status", "idle" if models else "no_model"),
        "episode": int(agent_state.get("episode", 0)),
        "total_reward": float(agent_state.get("total_reward", 0.0)),
        "win_rate": float(agent_state.get("win_rate", 0.0)),
        "last_updated": last_updated,
        "model_version": agent_state.get("model_version", latest_version),
        # Extended fields for the model inventory table.
        "model_dir": _relative_model_dir(_MODEL_DIR),
        "models": models,
        "count": len(models),
    }


def production_model_status() -> dict[str, Any]:
    """The production inference engine's own health, exactly as it reports it.

    `GET /api/ml/health` prefers these values over saved-model metadata for every
    field it can, so this *is* the operator's view of the model rather than an
    approximation of it. It carries its own `model_available` flag, which is the
    distinction that matters: a loaded model and a missing `.pkl` both answer —
    one with a model id and counts, the other without — and a caller must be able
    to tell which it got.

    Raises whatever the engine raises. The department handler converts that into
    `available: False` with the reason; a synthetic "all clear" here would be the
    fabricated-number defect.
    """
    from ml.inference_engine import get_inference_engine

    health = get_inference_engine().health()
    if not isinstance(health, dict):
        raise TypeError(f"inference engine health is {type(health).__name__}, not a mapping")
    return health


def signal_runtime_status() -> dict[str, Any]:
    """The signal pipeline's phase-by-phase status, from the engine itself.

    A pass-through on purpose. `get_signal_engine_status()` is already the one
    read shared by the admin surface, the signals API and `ml/__init__.py`; adding
    a second shape for the same data is how two surfaces start disagreeing about
    whether `phase4_deep` is ready.
    """
    from core.signal_engine import get_signal_engine_status

    status = get_signal_engine_status()
    if not isinstance(status, dict):
        raise TypeError(f"signal engine status is {type(status).__name__}, not a mapping")
    return status


__all__ = [
    "production_model_status",
    "rl_runtime_status",
    "signal_runtime_status",
]
