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
import asyncio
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
    """Write state atomically and durably.

    Two properties this needs and a plain `write_text` does not have, both of which
    only matter for a campaign measured in years:

    * ATOMIC — write to a temp file in the same directory, fsync, then
      `os.replace`. `write_text` truncates first, so a crash or a full disk between
      truncate and write leaves a zero-length file and every observation is gone.
    * DURABLE — fsync before the rename, so the rename cannot land while the
      contents are still only in the page cache.
    """
    import os
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    # Also fsync the directory, so the rename itself survives a power loss.
    try:
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass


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


class FeedUnavailable(RuntimeError):
    """No bar could be fetched, with the reason stated rather than inferred.

    The previous version caught ``Exception`` and returned None, which made every
    possible failure look like "no live feed answered". A missing key, a broken
    adapter and a network outage were indistinguishable — and someone reading the
    log would reasonably conclude they needed to buy a data subscription, when in
    fact the adapter was calling a method that did not exist.
    """


#: Environment variables any of which configures a gold feed (see GoldFeedManager).
FEED_KEY_ENV_VARS = (
    "GOLDAPI_IO_KEY",
    "METALS_DEV_KEY",
    "METALPRICEAPI_KEY",
    "METALS_API_KEY",
    "COMMODITY_PRICE_API_KEY",
)


def configured_feed_keys() -> list[str]:
    """Names (never values) of the feed-key variables that are set."""
    import os

    return [name for name in FEED_KEY_ENV_VARS if os.getenv(name, "").strip()]


#: How many daily bars to pull when scoring. The model's feature builder needs a
#: warm-up window; 400 calendar days of gold is comfortably more than the longest
#: rolling window in `build_extended_features`.
FEED_HISTORY_BARS = 400

#: The model's holding period, in daily bars. A position opens on a signal bar and
#: closes HORIZON bars later. Matches `xgb_horizon5_v3`.
HORIZON = 5


async def fetch_recent_bars(symbol: str, limit: int = FEED_HISTORY_BARS) -> list[dict[str, Any]]:
    """Recent DAILY OHLCV bars from a configured live feed.

    Returns ``[]`` when no source is configured. Raises :class:`FeedUnavailable`
    when a source is configured but the fetch broke.

    Bars are returned oldest-first as plain dicts matching the columns
    `build_inference_features` expects (open/high/low/close/volume), because the
    feature builder is not the place to translate feed dataclasses.
    """
    try:
        from data_layer.feeds.gold.manager import GoldFeedManager
    except Exception as exc:  # pragma: no cover
        raise FeedUnavailable(f"the gold feed module could not be imported: {exc}") from exc

    keys = configured_feed_keys()
    if not keys:
        return []

    manager = GoldFeedManager()
    feeds = [(src, feed) for src, feed in manager._feeds.items() if feed.is_configured]  # noqa: SLF001

    async def _read() -> list[Any]:
        errors: list[str] = []
        for src, feed in feeds:
            try:
                bars = await feed.fetch_ohlcv(timeframe="1d", limit=limit)
            except Exception as exc:
                errors.append(f"{src.value}: {type(exc).__name__}: {exc}")
                continue
            if bars:
                return list(bars)
            errors.append(f"{src.value}: returned no bars")
        raise FeedUnavailable(
            "gold feed key(s) set ("
            + ", ".join(keys)
            + ") but no bars arrived: "
            + "; ".join(errors)
        )

    try:
        raw = asyncio.run(_read())
    except FeedUnavailable:
        raise
    except Exception as exc:
        raise FeedUnavailable(
            f"a gold feed key is set ({', '.join(keys)}) but reading bars failed: "
            f"{type(exc).__name__}: {exc}"
        ) from exc

    out: list[dict[str, Any]] = []
    for bar in raw:
        if getattr(bar, "source", None) is not None and str(getattr(bar, "source", "")).lower().find(
            "synthetic"
        ) >= 0:
            raise FeedUnavailable(
                "the feed returned a bar marked synthetic; a synthetic price is not a "
                "forward observation and must not enter release evidence"
            )
        out.append(
            {
                "time": getattr(bar, "close_time", None) or getattr(bar, "open_time", None),
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "volume": float(getattr(bar, "volume", 0.0) or 0.0),
            }
        )
    out.sort(key=lambda r: r["time"])
    return out


def decide(bars: list[dict[str, Any]], confidence_floor: float = 0.55) -> dict[str, Any] | None:
    """Score the newest bar with the served model and return a decision, or None.

    This is the function whose ABSENCE made 600 trades unreachable: the campaign
    recorded bars and never turned one into a position, so `trades_recorded` could
    only ever be 0 no matter how long it ran or how good the feed was.

    Returns ``None`` when there is not enough history, no servable model, or the
    model is not confident enough. Returns a dict with ``side`` ('long'/'short'),
    ``confidence``, ``bar_time`` and ``close`` otherwise.
    """
    if len(bars) < HORIZON + 60:
        return None

    import numpy as np
    import pandas as pd

    frame = pd.DataFrame(bars)
    frame = frame.set_index("time")
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame.index = pd.to_datetime(frame.index, utc=True)

    try:
        from ml.features_extended import build_inference_features

        features = build_inference_features(frame)
    except Exception as exc:
        raise FeedUnavailable(f"feature construction failed: {type(exc).__name__}: {exc}") from exc
    if features is None or features.empty:
        raise FeedUnavailable("the feature builder produced nothing for the feed's bars")

    deficit: list[str] = []
    model = _load_scoring_model(deficit)
    if model is None:
        raise FeedUnavailable(
            "no model could be loaded to score the bar ("
            + ("; ".join(deficit) or "registry returned nothing")
            + "). A forward campaign with no scorable model records bars and no trades."
        )

    expected = list(getattr(model, "feature_names_in_", []))
    if not expected:
        raise FeedUnavailable("the model records no feature_names_in_; cannot align its contract")
    missing = [c for c in expected if c not in features.columns]
    if missing:
        raise FeedUnavailable(
            f"the model expects {len(expected)} features and the builder produced "
            f"{len(features.columns)} ({len(missing)} missing, e.g. {missing[:5]}). Refusing to "
            "zero-fill: a model fed zeros emits a confident number that describes nothing."
        )

    last = features[expected].iloc[[-1]]
    if not np.isfinite(last.to_numpy(dtype=float)).all():
        return None  # unmeasured input is not a signal

    probability_up = float(model.predict_proba(last)[:, 1][0])
    confidence = max(probability_up, 1.0 - probability_up)
    if confidence < confidence_floor:
        return None
    return {
        "side": "long" if probability_up >= 0.5 else "short",
        "confidence": round(confidence, 4),
        "bar_time": str(frame.index[-1]),
        "close": float(frame["close"].iloc[-1]),
    }


#: Registered versions known to be scorable by the current feature builder.
#: `xgb_horizon5_v3` is the SERVED model but is feature set 1, and the builder
#: emits feature set 2 — so it cannot be scored at all (ml/feature_set.py, and
#: EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA). A forward campaign whose scorer
#: cannot score is a campaign that records bars and no trades.
SCORABLE_MODEL_VERSIONS = ("xgb_horizon5_fs2",)


def _load_scoring_model(deficit: list[str] | None = None):
    """A model that the CURRENT feature builder can actually feed.

    Preference order, and why it is not simply "the served model":

    1. a registered version in :data:`SCORABLE_MODEL_VERSIONS`;
    2. whatever the registry serves, if it aligns.

    The served `xgb_horizon5_v3` is feature set 1. Scoring it against the feature
    set 2 builder is not a near miss — `inst_poc`/`inst_vah`/`inst_val` were
    REMOVED because they were raw price levels, so supplying them would feed the
    model a column whose meaning changed after training. `ml/feature_set.py`
    refuses that, correctly. The campaign must therefore score a feature-set-2
    artifact, and say so rather than silently producing zero trades.
    """
    from ml.model_registry import ModelRegistry

    registry = ModelRegistry()
    tried: list[str] = []
    for version in SCORABLE_MODEL_VERSIONS:
        try:
            model = registry.load_model(version)
        except Exception as exc:
            tried.append(f"{version}: {type(exc).__name__}")
            continue
        if model is not None:
            return model
        tried.append(f"{version}: not loadable")
    try:
        state = registry.serving_state() if hasattr(registry, "serving_state") else {}
        for key in ("promoted", "paper"):
            entry = state.get(key)
            if isinstance(entry, dict):
                entry = entry.get("version")
            if entry:
                model = registry.load_model(entry)
                if model is not None:
                    return model
    except Exception as exc:
        tried.append(f"registry serving state: {type(exc).__name__}")
    if deficit is not None:
        deficit.extend(tried)
    return None


def fetch_last_closed_bar(symbol: str) -> tuple[datetime, float] | None:
    """The most recent CLOSED daily bar from the platform's own feed.

    Returns None only when no source is CONFIGURED and none answered. Raises
    :class:`FeedUnavailable` when a source is configured but the fetch broke —
    that distinction is the whole point of this function, because the two states
    need different actions from an operator.

    It deliberately does NOT fall back to the frozen CSV: a forward campaign fed
    from a historical file is a replay.
    """
    try:
        from data_layer.feeds.gold.manager import GoldFeedManager
    except Exception as exc:  # pragma: no cover - import failure is not a feed state
        raise FeedUnavailable(f"the gold feed module could not be imported: {exc}") from exc

    manager = GoldFeedManager()

    # `GoldFeedManager` is deliberately asynchronous: `start()` launches the poll
    # loops and `get_latest_tick()` reads the latest tick from them. An earlier
    # version of this function called a price-accessor that has never existed on
    # this class, and swallowed the resulting AttributeError as "no feed". It
    # therefore could not have collected a bar even with a valid key, and reported
    # that as having no subscription. See tests/unit/test_the_campaign_can_actually_read_a_feed.py.
    if not configured_feed_keys():
        # Nothing to start: the manager logs this itself, but saying it here means
        # the campaign's own log names the variable to set.
        return None

    import asyncio

    async def _read() -> Any:
        await manager.start()
        try:
            # One poll interval is enough for a REST source to produce a tick; the
            # websocket-backed source pushes on connect. Bounded so `--once` cannot
            # hang forever waiting for a market that is closed.
            for _ in range(20):
                tick = manager.get_latest_tick()
                if tick is not None:
                    return tick
                await asyncio.sleep(0.5)
            return None
        finally:
            try:
                await manager.stop()
            except Exception:
                pass

    try:
        tick = asyncio.run(_read())
    except FeedUnavailable:
        raise
    except Exception as exc:
        raise FeedUnavailable(
            f"a gold feed key is set ({', '.join(configured_feed_keys())}) but reading a "
            f"tick failed: {type(exc).__name__}: {exc}"
        ) from exc

    if tick is None:
        raise FeedUnavailable(
            "a gold feed key is set ("
            + ", ".join(configured_feed_keys())
            + ") but no tick arrived — the source may be rate-limited or the market closed"
        )

    if getattr(tick, "is_synthetic", False):
        raise FeedUnavailable(
            "the feed returned a tick marked synthetic; a synthetic price is not a "
            "forward observation and must not enter release evidence"
        )

    value = float(getattr(tick, "mid", 0.0) or 0.0)
    if value <= 0:
        raise FeedUnavailable(f"the feed returned a non-positive price ({value!r})")

    # A daily bar only closes at the UTC day boundary; the newest bar we can
    # honestly call "closed" is the one for yesterday.
    now = _now()
    closed_at = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return closed_at, value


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



def _tick(state: dict[str, Any], bars: list[dict[str, Any]], now: datetime, args: Any, *, dry_run: bool) -> None:
    """Advance the campaign by one bar: close any due position, then decide.

    Exit-before-entry, so a position is never counted twice and the holding period
    is exact. Both branches write to `state["trades"]`, which is the list the gate
    reads — the campaign previously never appended to it, so `trades_recorded` was
    structurally pinned at zero.
    """
    newest = bars[-1]
    bar_at = newest["time"]
    if isinstance(bar_at, str):
        bar_at = datetime.fromisoformat(bar_at)
    if bar_at.tzinfo is None:
        bar_at = bar_at.replace(tzinfo=UTC)

    ok, why = accept_bar(state, bar_at, now)
    if not ok:
        print(f"[{now.isoformat()}] bar refused: {why}")
        return

    state["bars_observed"] = int(state.get("bars_observed", 0)) + 1
    state["last_bar_at"] = bar_at.isoformat()
    state.setdefault("observations", []).append(
        {"bar_at": bar_at.isoformat(), "close": newest["close"], "observed_at": now.isoformat()}
    )
    print(f"[{now.isoformat()}] accepted bar {bar_at.isoformat()} close={newest['close']}")

    trades: list[dict[str, Any]] = state.setdefault("trades", [])
    open_trade = next((t for t in trades if t.get("closed_at") is None), None)

    # Exit first: a position closes once the horizon has elapsed in BARS.
    #
    # `bars_held` is incremented once per accepted bar after entry, rather than
    # derived from `len(bar_index) - 1 - entry_index`. An earlier version did the
    # latter and read the index BEFORE appending the current bar, so every position
    # exited one bar early — a holding-period bug that would have biased every
    # recorded return and been invisible in the sample count.
    if open_trade is not None:
        open_trade["bars_held"] = int(open_trade.get("bars_held", 0)) + 1
        if open_trade["bars_held"] >= open_trade["horizon"]:
            entry = float(open_trade["entry_price"])
            exit_price = float(newest["close"])
            sign = 1.0 if open_trade["side"] == "long" else -1.0
            gross = sign * (exit_price - entry) / entry
            cost = 2.5 / 10_000.0  # 2.5 bps round trip, same as the replay campaign
            open_trade["exit_price"] = exit_price
            open_trade["closed_at"] = bar_at.isoformat()
            open_trade["net_return"] = round(gross - cost, 8)
            print(
                f"[{now.isoformat()}] closed {open_trade['side']} at {exit_price} "
                f"net_return={open_trade['net_return']:+.6f}"
            )
        else:
            print(f"[{now.isoformat()}] holding {open_trade['side']} (horizon not reached)")

    state.setdefault("bar_index", []).append(bar_at.isoformat())
    state["bar_index"] = state["bar_index"][-2000:]  # unbounded growth serves nothing

    has_open = any(t.get("closed_at") is None for t in trades)
    if has_open:
        return

    try:
        decision = decide(bars, confidence_floor=getattr(args, "min_confidence", 0.55))
    except FeedUnavailable as exc:
        print(f"[{now.isoformat()}] cannot score this bar: {exc}")
        return
    if decision is None:
        print(f"[{now.isoformat()}] no signal at this bar")
        return

    trades.append(
        {
            "side": decision["side"],
            "confidence": decision["confidence"],
            "entry_price": decision["close"],
            "entry_at": bar_at.isoformat(),
            "entry_index": len(state["bar_index"]) - 1,
            "horizon": HORIZON,
            "bars_held": 0,
            "closed_at": None,
        }
    )
    print(
        f"[{now.isoformat()}] OPENED {decision['side']} at {decision['close']} "
        f"confidence={decision['confidence']:.3f}"
    )



def _install_stop_handlers() -> dict[str, bool]:
    """Turn SIGINT/SIGTERM into a flag so the loop can save before exiting."""
    import signal

    flag = {"requested": False}

    def _request(signum, frame):  # noqa: ANN001, ARG001
        flag["requested"] = True

    for name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, _request)
            except (ValueError, OSError):
                pass  # not the main thread; the loop still checks the flag
    return flag


def _sleep_until(*, sleep_seconds: float, stop: dict[str, bool]) -> None:
    """Sleep in ≤2s slices so a stop request is noticed quickly."""
    remaining = max(0.0, float(sleep_seconds))
    while remaining > 0 and not stop["requested"]:
        slice_seconds = min(2.0, remaining)
        time.sleep(slice_seconds)
        remaining -= slice_seconds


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
    parser.add_argument(
        "--forever",
        action="store_true",
        help="run until stopped (the mode a release campaign uses); state is saved after "
        "every tick",
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=0.55,
        help="minimum model confidence to open a position (default 0.55)",
    )
    parser.add_argument("--dry-run", action="store_true", help="report without writing state")
    args = parser.parse_args(argv)

    path = Path(args.state)
    state = load_state(path)
    now = _now()

    if state.get("started_at") is None:
        state["started_at"] = now.isoformat()
        print(f"campaign started at {state['started_at']}")

    # `--forever` exists because this is the mode a release campaign actually
    # runs in: a 5-bar horizon means ~6 trades a month, so the process must stay
    # up for years, not for `--max-iterations` ticks. Without it the only way to
    # run a campaign is a shell loop that restarts the Python process every tick,
    # which reloads the model and the feature builder each time.
    if args.forever:
        iterations = None
    elif args.once:
        iterations = 1
    else:
        iterations = max(1, args.max_iterations)

    stop = _install_stop_handlers()

    i = 0
    while (iterations is None or i < iterations) and not stop["requested"]:
        now = _now()
        try:
            bars = asyncio.run(fetch_recent_bars(args.symbol))
            feed_error = None
        except FeedUnavailable as exc:
            bars = []
            feed_error = str(exc)

        if feed_error:
            print(
                f"[{now.isoformat()}] FEED ERROR for {args.symbol}: {feed_error}\n"
                "  This is NOT the same as having no data subscription: a source is "
                "configured and it failed. Nothing was recorded."
            )
        elif not bars:
            print(
                f"[{now.isoformat()}] no live feed answered for {args.symbol}: nothing "
                "observed. Set one of "
                + ", ".join(FEED_KEY_ENV_VARS)
                + " to collect forward evidence. A forward campaign without a live "
                "source records no evidence rather than borrowing the historical file."
            )
        else:
            _tick(state, bars, now, args, dry_run=args.dry_run)

        # Persist after EVERY tick, not once at the end. A campaign that saves on
        # exit loses everything since the last clean shutdown — and over years a
        # crash, a reboot or a deploy is a certainty, not a risk.
        if not args.dry_run:
            save_state(path, state)

        i += 1
        if iterations is not None and i >= iterations:
            break
        # Sleep in short slices so SIGTERM is honoured promptly instead of after a
        # full 15-minute interval.
        _sleep_until(sleep_seconds=args.interval_seconds, stop=stop)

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
