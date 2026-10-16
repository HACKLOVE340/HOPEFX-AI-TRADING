# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Model Intelligence — the door the signal engine, the ML model and the RL agent did not have.

Measured before this module existed: `ai/departments/__init__.py` declared
twelve departments, sixty-odd actions, and **not one of them concerned a signal,
a model, an inference or a policy**. The AI core could backtest a strategy
(`research_intelligence.run_backtest`) and score a regime, but could not answer
the questions a trading platform exists to answer: *is a model loaded, is the
signal pipeline ready, has the RL agent ever produced a checkpoint?* The three
capabilities were implemented, tested, exported over HTTP — and unreachable from
the intelligence layer they belong to. The owner's instruction was that signal
generation, ML, RL and the AI core must work as **one**; this department is the
missing edge in that graph.

Three properties, and none of them is a style preference:

* **Delegation, not re-derivation.** Each handler calls the one function that
  already owns its answer — `ml.runtime_status.production_model_status()`,
  `ml.runtime_status.signal_runtime_status()`,
  `ml.runtime_status.rl_runtime_status()` — the same calls the operator-facing
  routes make (see that module's docstring). A handler that assembled its own
  status dict from the same files and Redis keys would be a second
  implementation of one rule, which is the defect shape this audit keeps
  finding: the two copies drift, and the one nobody is looking at is wrong.
* **READ_ONLY, and structurally so.** These handlers read and nothing else:
  no training run, no promotion, no prediction, no flag flip, no write. That is
  what lets them be registered on the bus without an approval gate, and it is
  what makes `ai/agent/sweep.py` safe to call them on a timer — a sweep must not
  retrain a model any more than it must place an order.
* **`available: False` with a reason, never a plausible number.** Where a
  backend is missing — no PyTorch, no Redis, an engine that will not construct —
  the answer says so. The failure shape deliberately shares no key with the
  success shape, so a consumer cannot read a headline out of a refusal. This is
  the `research._unavailable` contract, imported rather than copied: one
  definition of "we do not have this measurement" for every department.
"""

from __future__ import annotations

import logging
from typing import Any

# The shared refusal shape. Imported from the department that defined it rather
# than re-written: two functions that build "the honest answer when the real call
# could not be made" are two functions that can disagree about what honest looks
# like, and the whole point of the shape is that a consumer can rely on it.
from .research import _unavailable

logger = logging.getLogger(__name__)


def signal_status(**_: Any) -> dict[str, Any]:
    """The signal pipeline's own phase-by-phase state.

    Answers what the engine itself reports: whether ML is available at all, which
    symbols it is running, at what interval, whether auto-trade is on, and the
    state of the four phase stores (MTF fusion, anomaly, online learner, deep
    ensemble). It is the read-only twin of `core/signal_engine.py`'s
    `get_signal_engine_status()` — the same function `api/admin.py`,
    `api/signals.py` and `ml/__init__.py` already call, so a number here and a
    number on the admin page are the same number.

    No new computation happens on this path, on purpose: a handler that scored a
    signal would be a second signal generator, and the platform must have one.
    """
    try:
        from ml.runtime_status import signal_runtime_status
    except Exception as exc:
        return _unavailable(f"signal_status_unimportable: {type(exc).__name__}: {exc}")

    try:
        status = signal_runtime_status()
    except Exception as exc:
        logger.warning("model_intelligence.signal_status failed (%s)", exc)
        return _unavailable(f"signal_status_failed: {type(exc).__name__}: {exc}")

    return {"available": True, "status": status}


def model_status(**_: Any) -> dict[str, Any]:
    """The production inference engine's health, as the engine reports it.

    Carries the distinction that matters more than any single field:
    `model_available`. A loaded model answers with a model id, an OOS accuracy
    and live predict/fallback counters; a missing artifact answers with the same
    shape and `model_available: False`. A caller that cannot tell those apart
    will report a fallback-only platform as a healthy one.
    """
    try:
        from ml.runtime_status import production_model_status
    except Exception as exc:
        return _unavailable(f"model_status_unimportable: {type(exc).__name__}: {exc}")

    try:
        health = production_model_status()
    except Exception as exc:
        # The common case in a bare checkout is a missing dependency (no
        # PyTorch), which is a real environment fact and not a bug in this path.
        logger.warning("model_intelligence.model_status failed (%s)", exc)
        return _unavailable(f"model_status_failed: {type(exc).__name__}: {exc}")

    return {"available": True, "model": health}


def rl_status(**_: Any) -> dict[str, Any]:
    """The RL agent's state and its saved-checkpoint inventory.

    Checkpoints are read from disk and the live agent state from the
    `rl:agent:status` key, exactly as `GET /api/ml/rl/status` does. An empty
    inventory is a real answer — nothing has been trained on this box — and is
    distinct from a Redis that could not be reached, which leaves the inventory
    intact and simply reports no live agent.
    """
    try:
        from ml.runtime_status import rl_runtime_status
    except Exception as exc:
        return _unavailable(f"rl_status_unimportable: {type(exc).__name__}: {exc}")

    try:
        status = rl_runtime_status()
    except Exception as exc:
        logger.warning("model_intelligence.rl_status failed (%s)", exc)
        return _unavailable(f"rl_status_failed: {type(exc).__name__}: {exc}")

    return {"available": True, "agent": status}


__all__ = ["model_status", "rl_status", "signal_status"]
