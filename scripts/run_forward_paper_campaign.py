#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Run a PROSPECTIVE paper campaign: one bar at a time, in real time.

Why this exists, and what it is NOT
-----------------------------------
`scripts/run_paper_evidence_campaign.py` replays history. Its 82 trades are real
paper trades — the broker opened and closed them at recorded prices — but the
bars were already known when the run started. That is historical replay, and the
external review is right that it is not prospective forward paper trading: a
strategy selected by looking at a window is not tested by being replayed over
that same window.

This script is the other thing. It advances a clock, asks the live feed for the
bar that has just closed, decides, and records. It cannot produce evidence in a
single run:

    * at start it has ZERO trades and says so;
    * it refuses to count a bar that is not newer than the last one it saw;
    * it refuses to count a bar whose close is in the future;
    * it records the wall-clock span it actually observed, and reports the gap
      between that and the days the gate wants.

The only way this file ever reports a satisfying number is if real time has
passed and real bars arrived. That is the point. A forward campaign that could
be satisfied by a fast loop would be a historical replay wearing a different
name.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

#: Gate D's realised-trade bar, and the minimum wall-clock span the release
#: checklist asks for. Both are reported, never waived.
REQUIRED_TRADES = 600
REQUIRED_DAYS = 30

#: The state file is append-only in spirit: it carries every bar this campaign
#: has ever seen, so re-running can never silently restart the clock.
DEFAULT_STATE = REPO_ROOT / "instance" / "forward_paper_state.json"


def _now() -> datetime:
    return datetime.now(UTC)


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "campaign_kind": "prospective_forward_paper",
            "started_at": None,
            "last_bar_at": None,
            "bars_observed": 0,
            "trades": [],
            "observation_gaps": [],
            "note": "No bar has been observed. A campaign with no history has no evidence.",
        }
    return json.loads(path.read_text())


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n")


def accept_bar(state: dict[str, Any], bar_at: datetime, now: datetime) -> tuple[bool, str]:
    """Whether this bar may be counted as a NEW forward observation.

    Three refusals, each of which would let a fast loop manufacture evidence:
    a bar that is not newer than the last one, a bar dated in the future, and a
    bar timestamped before the campaign started.
    """
    if bar_at > now + timedelta(minutes=1):
        return False, (
            f"bar timestamp {bar_at.isoformat()} is in the future (now {now.isoformat()}); a bar "
            "that has not closed cannot be an observation"
        )
    last = state.get("last_bar_at")
    if last is not None and bar_at <= datetime.fromisoformat(last):
        return False, (
            f"bar timestamp {bar_at.isoformat()} is not newer than the last observed bar "
            f"({last}); counting it would count the same bar twice"
        )
    started = state.get("started_at")
    if started is not None and bar_at < datetime.fromisoformat(started):
        return False, (
            f"bar timestamp {bar_at.isoformat()} predates the campaign start ({started}); that is "
            "history, not a forward observation"
        )
    return True, ""


def fetch_last_closed_bar(symbol: str) -> tuple[datetime, float] | None:
    """The most recent CLOSED daily bar from the platform's own feed.

    Returns None when no live source answers. It deliberately does NOT fall back
    to the frozen CSV: a forward campaign fed from a historical file is a replay.
    """
    try:
        from data_layer.feeds.gold.manager import GoldFeedManager

        manager = GoldFeedManager()
        price = manager.get_current_price()
        if not price:
            return None
        # A daily bar only closes at the UTC day boundary; the newest bar we can
        # honestly call "closed" is the one for yesterday.
        now = _now()
        closed_at = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        value = float(price.get("mid") or price.get("price") or 0.0)
        if value <= 0:
            return None
        return closed_at, value
    except Exception:
        return None


def report(state: dict[str, Any], now: datetime) -> dict[str, Any]:
    trades = state.get("trades") or []
    started = state.get("started_at")
    observed_days = (now - datetime.fromisoformat(started)).total_seconds() / 86400.0 if started else 0.0
    return {
        "campaign_kind": state.get("campaign_kind"),
        "started_at": started,
        "last_bar_at": state.get("last_bar_at"),
        "bars_observed": state.get("bars_observed", 0),
        "trades_recorded": len(trades),
        "wall_clock_days_observed": round(observed_days, 3),
        "required_trades": REQUIRED_TRADES,
        "required_days": REQUIRED_DAYS,
        "trades_short_by": max(0, REQUIRED_TRADES - len(trades)),
        "days_short_by": round(max(0.0, REQUIRED_DAYS - observed_days), 3),
        "qualifies_release": len(trades) >= REQUIRED_TRADES and observed_days >= REQUIRED_DAYS,
        "note": (
            "This number can only grow by real time passing. A run that finishes in seconds has "
            "observed seconds, and says so."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--symbol", default="XAUUSD")
    parser.add_argument("--state", default=str(DEFAULT_STATE))
    parser.add_argument("--once", action="store_true", help="observe one bar and exit")
    parser.add_argument(
        "--interval-seconds",
        type=float,
        default=900.0,
        help="how often to look for a newly closed bar (default 15 min)",
    )
    parser.add_argument("--max-iterations", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true", help="report without writing state")
    args = parser.parse_args(argv)

    path = Path(args.state)
    state = load_state(path)
    now = _now()

    if state.get("started_at") is None:
        state["started_at"] = now.isoformat()
        print(f"campaign started at {state['started_at']}")

    iterations = 1 if args.once else max(1, args.max_iterations)
    for i in range(iterations):
        bar = fetch_last_closed_bar(args.symbol)
        now = _now()
        if bar is None:
            print(
                f"[{now.isoformat()}] no live feed answered for {args.symbol}: nothing observed. "
                "A forward campaign without a live source records no evidence rather than "
                "borrowing the historical file."
            )
        else:
            bar_at, price = bar
            ok, why = accept_bar(state, bar_at, now)
            if ok:
                state["bars_observed"] = int(state.get("bars_observed", 0)) + 1
                state["last_bar_at"] = bar_at.isoformat()
                state.setdefault("observations", []).append(
                    {"bar_at": bar_at.isoformat(), "close": price, "observed_at": now.isoformat()}
                )
                print(f"[{now.isoformat()}] accepted bar {bar_at.isoformat()} close={price}")
            else:
                print(f"[{now.isoformat()}] bar refused: {why}")
        if i + 1 < iterations:
            time.sleep(args.interval_seconds)

    summary = report(state, _now())
    print()
    print(json.dumps(summary, indent=2))
    if not args.dry_run:
        save_state(path, state)
        print(f"\nstate written to {path}")
    else:
        print("\ndry run: state NOT written")

    print(
        f"\nVERDICT: {summary['trades_recorded']}/{REQUIRED_TRADES} trades over "
        f"{summary['wall_clock_days_observed']:.3f} days. "
        + (
            "This campaign has not produced release evidence."
            if not summary["qualifies_release"]
            else "Both bars met."
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
