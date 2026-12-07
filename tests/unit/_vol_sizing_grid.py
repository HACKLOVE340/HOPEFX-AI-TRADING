# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The signal grid behind the volatility-targeting "switch off" baseline.

`tests/unit/fixtures/vol_targeting/size_order_baseline.json` was written by
`record()` on the tree BEFORE volatility targeting existed (parent of the
commit that added `risk/vol_targeting.py`). The test compares today's
`size_order` output, with the switch off, against those recorded values with
exact equality on `repr(float)`, because "unchanged" means byte-for-byte, not
approximately.

Regenerate only if sizing is deliberately changed by some other decision:
    python -c "import tests.unit._vol_sizing_grid as g; g.write()"
"""

from __future__ import annotations

import itertools
import json
import time
from pathlib import Path

BASELINE = Path(__file__).parent / "fixtures" / "vol_targeting" / "size_order_baseline.json"

EQUITIES = (10_000.0, 100_000.0, 1_000_000.0)
PROBS = (0.52, 0.55, 0.6, 0.7, 0.9)
CONFS = (0.3, 0.7, 0.95)
MIDS = (1800.0, 3300.0, 4000.0)
STOPS = (None, 0.005, 0.05)  # stop distance as a fraction of mid, None = default stop
DIRECTIONS = ("long", "short")


def cases():
    for eq, p, c, mid, stop, d in itertools.product(EQUITIES, PROBS, CONFS, MIDS, STOPS, DIRECTIONS):
        yield {"equity": eq, "prob": p, "conf": c, "mid": mid, "stop": stop, "direction": d}


def key(case: dict) -> str:
    return "|".join(f"{k}={case[k]!r}" for k in sorted(case))


def size(rm, case: dict):
    from risk.manager import _MinimalSignal

    mid = case["mid"]
    sl = tp = None
    if case["stop"] is not None:
        dist = mid * case["stop"]
        if case["direction"] == "long":
            sl, tp = mid - dist, mid + 2 * dist
        else:
            sl, tp = mid + dist, mid - 2 * dist
    sig = _MinimalSignal(
        symbol="XAU_USD",
        direction=case["direction"],
        confidence=case["conf"],
        probability=case["prob"],
        tick_mid=mid,
        data_quality=1.0,
        tick_ts=time.time(),
        stop_loss_price=sl,
        take_profit_price=tp,
    )
    return rm.size_order(sig, equity_override=case["equity"])


def observe(result) -> dict:
    return {
        "quantity": repr(result.quantity),
        "notional_usd": repr(result.notional_usd),
        "stop_loss_usd": repr(result.stop_loss_usd),
        "take_profit_usd": repr(result.take_profit_usd),
        "risk_usd": repr(result.risk_usd),
        "kelly_f": repr(result.kelly_f),
        "quality_f": repr(result.quality_f),
        "sentiment_f": repr(result.sentiment_f),
        "impact_f": repr(result.impact_f),
        "dd_f": repr(result.dd_f),
        "reason": result.reason,
    }


def record() -> dict:
    from risk.manager import RiskManager

    rm = RiskManager(initial_balance=100_000.0)
    return {key(c): observe(size(rm, c)) for c in cases()}


def write() -> None:
    BASELINE.write_text(json.dumps(record(), indent=0, sort_keys=True) + "\n")
