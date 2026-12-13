# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The trade cost the model gates charge, from the one place it was measured.

Gate M (``scripts/ci/gate_m_ml_edge.py``) and Gate D (``ml/verify_model.py``)
both charge this cost (ADRs 0075 and 0076, accepted by 0077, owner decision 2026-12-12). It is the
mean per-trade cost the paper broker measured on its own closed trades, fill
against mid (``ml/saved_models/paper_evidence.json``,
``summary.measured_cost_bps_per_trade``; 4.106 bps over 82 trades, recorded
2026-11-18). It comes from the paper simulator's slippage model, not a real
venue, so real fills may cost more.

``STRESS_COST_BPS`` is a harsher figure both gates always compute and report
beside their verdict. It is not a pass mark. Before a model is considered for
live trading it must also stay profitable at this cost; that rule is recorded in
docs/production/release-gates.md and is not wired into any control.

Stdlib only, so the gates can import it without the numerical stack.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

#: Where the measured cost lives.
PAPER_EVIDENCE = Path(__file__).resolve().parent / "saved_models" / "paper_evidence.json"

#: The cost stress both gates report next to their result (owner decision
#: 2026-12-12, delegated: "6.1 or lesser" — 6 bps chosen). Reported, not gated.
STRESS_COST_BPS = 6.0


def measured_cost_bps(path: str | Path = PAPER_EVIDENCE) -> float | None:
    """The per-trade cost the paper broker measured, in bps, or ``None``.

    ``None`` is no measurement: a missing file, unreadable JSON, or a missing,
    non-numeric, non-finite or non-positive value. It is never zero.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    summary = data.get("summary") if isinstance(data, dict) else None
    raw = summary.get("measured_cost_bps_per_trade") if isinstance(summary, dict) else None
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    value = float(raw)
    return value if math.isfinite(value) and value > 0.0 else None


__all__ = ["PAPER_EVIDENCE", "STRESS_COST_BPS", "measured_cost_bps"]
