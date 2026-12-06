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
import contextlib
import json
import statistics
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
#: The gate's fixed annualisation convention (OD-06, kept 2026-11-14). Carried here
#: so evidence is computed the same way the gate will recompute it.
ANNUALISATION_FACTOR = 10.0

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
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise
    # Also fsync the directory, so the rename itself survives a power loss.
    try:
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    # directory fsync after an atomic rename is best-effort; unsupported on some platforms
    except OSError:  # healer: ignore
        pass


#: How old the newest bar may be before it is refused as STALE.
#:
#: Without this, a feed that freezes — an expired key, a dead poll loop, a cached
#: response — keeps answering with the same old price, and every tick counts it as
#: a fresh observation. `last_bar_at` already blocks the SAME bar twice; this
#: blocks a bar that never advances. Daily bars, so the newest closed bar is
#: normally under two days old; three allows for a weekend plus a holiday.
MAX_BAR_AGE = timedelta(days=3)


def accept_bar(state: dict[str, Any], bar_at: datetime, now: datetime) -> tuple[bool, str]:
    """Whether this bar may be counted as a NEW forward observation.

    Four refusals, each of which would let a broken feed manufacture evidence:
    a bar that is not newer than the last one, a bar dated in the future, a bar
    timestamped before the campaign started, and a bar so old that the feed has
    stopped advancing. The last one was missing: a frozen feed returned the same
    old price for ever and `last_bar_at` only catches a REPEATED bar, not a bar
    that is simply ancient on first sight.
    """
    if bar_at > now + timedelta(minutes=1):
        return False, (
            f"bar timestamp {bar_at.isoformat()} is in the future (now {now.isoformat()}); a bar "
            "that has not closed cannot be an observation"
        )
    age = now - bar_at
    if age > MAX_BAR_AGE:
        return False, (
            f"bar timestamp {bar_at.isoformat()} is {age.total_seconds() / 86400.0:.1f} days old "
            f"(now {now.isoformat()}, limit {MAX_BAR_AGE.days} days). A feed that has stopped "
            "advancing is not producing forward observations, and counting a stale bar would "
            "record the same market twice under different dates."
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


def _run_coroutine(coro_factory):
    """Run *coro_factory()* — a zero-argument CALLABLE returning a coroutine — to completion, inside or outside a running loop.

    `asyncio.run()` raises "cannot be called from a running event loop", so any
    caller that is already async — a test, a future async entry point, an API
    handler — could not call `fetch_recent_bars` at all, and the failure surfaced
    as `FeedUnavailable` wrapping a RuntimeError. That is the same conflation this
    module was fixed to stop making: a programming error presented as a feed
    problem. When a loop is already running the coroutine is executed on a fresh
    loop in a worker thread, which is safe because the fetch holds no loop-bound
    state.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())

    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(coro_factory())).result()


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
    feeds = [(src, feed) for src, feed in manager._feeds.items() if feed.is_configured]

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
            "gold feed key(s) set (" + ", ".join(keys) + ") but no bars arrived: " + "; ".join(errors)
        )

    try:
        raw = _run_coroutine(_read)
    except FeedUnavailable:
        raise
    except Exception as exc:
        raise FeedUnavailable(
            f"a gold feed key is set ({', '.join(keys)}) but reading bars failed: {type(exc).__name__}: {exc}"
        ) from exc

    out: list[dict[str, Any]] = []
    for bar in raw:
        # A SYNTHETIC BAR IS NOT AN OBSERVATION. `GoldFeedManager` can be backed by a
        # provider that fills gaps with modelled prices, and `is_synthetic` /
        # `source='synthetic'` is the feed saying so. Recording one would put a
        # modelled price into release evidence, which is the substitution this whole
        # campaign exists to refuse.
        #
        # This guard was lost when the dead `fetch_last_closed_bar` — which carried
        # the only copy — was deleted (F269). That deletion was checked for the
        # functions it removed and not for the CHECKS it removed; the F260 probe
        # caught it, which is exactly what the tripwires are for.
        if getattr(bar, "is_synthetic", False):
            raise FeedUnavailable(
                "the feed returned a bar marked is_synthetic=True; a modelled price is not a "
                "forward observation and must not enter release evidence"
            )
        source = getattr(bar, "source", None)
        if source is not None and "synthetic" in str(source).lower():
            raise FeedUnavailable(
                # error text that REFUSES a synthetic price
                f"the feed returned a bar whose source is {source!r}; a synthetic price is not "  # healer: ignore
                "a forward observation and must not enter release evidence"
            )
        row = {
            "time": getattr(bar, "close_time", None) or getattr(bar, "open_time", None),
            "open": float(bar.open),
            "high": float(bar.high),
            "low": float(bar.low),
            "close": float(bar.close),
            "volume": float(getattr(bar, "volume", 0.0) or 0.0),
        }
        # A NON-POSITIVE PRICE IS A MISSING PRICE, NOT A CHEAP ONE. Providers return
        # 0.0 or a negative sentinel on a failed or rate-limited request. Carried
        # through, it becomes a return of -100% or a sign-flipped P&L, and the
        # campaign would report a catastrophic month that never happened. Like the
        # synthetic guard, the only copy of this check lived in the deleted
        # `fetch_last_closed_bar`; this is it, on the path that runs.
        for field in ("open", "high", "low", "close"):
            if not (row[field] > 0):
                raise FeedUnavailable(
                    f"the feed returned a {field} price of {row[field]!r} for the bar at "
                    f"{row['time']!r}; a non-positive price is a failed fetch, not a market "
                    "observation"
                )
        out.append(row)
    out.sort(key=lambda r: r["time"])

    # A BAR MUST BE CLOSED AND ALIGNED BEFORE IT CAN BE AN OBSERVATION.
    #
    # `fetch_last_closed_bar` used to label the newest TICK `now - 1 day` at
    # midnight, discarding the tick's own timestamp. A 14:00 tick became "yesterday
    # 00:00" — a timestamp for a bar that never existed, at a price that was not
    # that bar's close. That function was dead code, which is why F260's fix did not
    # surface it, and dead code that fabricates is still a trap for the next reader.
    # It is deleted. These checks put the same guard on the path that actually runs.
    now = _now()
    seen: set[datetime] = set()
    for row in out:
        stamp = row["time"]
        if not isinstance(stamp, datetime):
            raise FeedUnavailable(
                f"a feed bar carries no datetime timestamp ({stamp!r}); a bar without its own "
                "time cannot be a forward observation"
            )
        if stamp.tzinfo is None:
            raise FeedUnavailable(
                f"a feed bar timestamp has no timezone ({stamp.isoformat()}); a naive bar time "
                "cannot be compared to the campaign clock"
            )
        if stamp > now:
            raise FeedUnavailable(
                f"the newest feed bar is stamped {stamp.isoformat()}, which is in the FUTURE "
                f"(now {now.isoformat()}); an unclosed bar is not an observation"
            )
        if stamp in seen:
            raise FeedUnavailable(
                f"the feed returned two bars stamped {stamp.isoformat()}; a duplicated bar "
                "would be counted as two observations"
            )
        seen.add(stamp)

    if not out:
        raise FeedUnavailable("the feed returned no usable bars")
    newest = out[-1]
    # DAILY BARS ONLY. The campaign's horizon and the gate's reconciliation are both
    # in days; an hourly bar fed into a 5-bar horizon would measure five hours.
    if newest["time"].time() != datetime.min.time():
        raise FeedUnavailable(
            f"the newest bar is stamped {newest['time'].isoformat()}, which is not aligned to a "
            "UTC day boundary. The campaign's horizon is in DAILY bars; an intraday bar would "
            "make 'hold 5 bars' mean something else."
        )
    if newest["time"].date() >= now.date():
        raise FeedUnavailable(
            f"the newest bar is stamped {newest['time'].isoformat()} and today is "
            f"{now.date().isoformat()}; today's daily bar has not closed yet"
        )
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
            _remember_model(version, model)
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
                    _remember_model(str(entry), model)
                    return model
    except Exception as exc:
        tried.append(f"registry serving state: {type(exc).__name__}")
    if deficit is not None:
        deficit.extend(tried)
    return None


#: What the campaign scored with, so evidence can be BOUND to it.
#:
#: Gate D refuses a ledger whose `model_sha256` does not equal the active
#: artifact's digest. A campaign that records trades without recording which
#: bytes produced them therefore cannot produce qualifying evidence even in
#: principle — the gate has nothing to bind the rows to. This is set at load time
#: and copied into every trade row, then checked at export.
_SCORED_WITH: dict[str, Any] = {}


def _remember_model(version: str, model: Any) -> None:
    """Record the version and artifact digest the campaign is scoring with."""
    _SCORED_WITH.clear()
    _SCORED_WITH["version"] = version
    _SCORED_WITH["model_sha256"] = _model_digest(model)
    _SCORED_WITH["model_file"] = _model_file_name(model)


def _model_file_name(model: Any) -> str:
    """Best-effort source filename for the loaded artifact."""
    version = _SCORED_WITH.get("version")
    return f"{version}.pkl" if version else "unknown.pkl"


def _model_digest(model: Any) -> str | None:
    """sha256 of the artifact file backing *model*, via the registry's own resolver."""
    version = _SCORED_WITH.get("version")
    if not version:
        return None
    try:
        import hashlib
        import json

        from ml.model_registry import ModelRegistry

        registry = ModelRegistry()
        versions = json.loads(registry._path.read_text()).get("versions") or {}
        entry = versions.get(version)
        if not isinstance(entry, dict):
            return None
        path = registry._resolve_artifact(entry)
        if not path.exists():
            return None
        digest = hashlib.sha256()
        digest.update(path.read_bytes())
        return digest.hexdigest()
    except Exception:
        return None


def gate_verdict(state: dict[str, Any]) -> tuple[bool | None, str]:
    """Ask Gate D whether the campaign's evidence qualifies. Never decide it here.

    The campaign used to compute `qualifies_release` itself, as
    ``len(trades) >= 600 and days >= 30``. That is a self-assessment by COUNT: it
    consults no gate, checks no binding, cross-checks no digest, and would have
    said "qualifies" for 600 rows of anything at all. The gate exists precisely
    because a count is not evidence.

    Returns ``(None, reason)`` when the verdict cannot be established — because
    the export failed, the gate could not be imported, or no evidence was
    exported. None is not False: "the gate has not spoken" and "the gate said no"
    are different answers and the report prints them differently.
    """
    path = state.get("_evidence_out")
    if not path:
        return None, ("no evidence has been exported for a gate to judge; run with --export-evidence")
    try:
        from ml.verify_model import validate_trade_evidence
    except Exception as exc:
        return None, f"the gate's validator could not be imported ({type(exc).__name__}: {exc})"

    digest = state.get("_evidence_digest")
    if not digest:
        return None, "the exported ledger records no model digest, so it binds no artifact"
    try:
        passed, reason, _metrics = validate_trade_evidence(
            Path(path), digest, require_realized=True, expected_horizon=HORIZON
        )
    except Exception as exc:
        return None, f"the gate raised while validating the ledger ({type(exc).__name__}: {exc})"
    return bool(passed), reason


def report(state: dict[str, Any], now: datetime) -> dict[str, Any]:
    trades = [t for t in (state.get("trades") or []) if t.get("closed_at")]
    started = state.get("started_at")
    observed_days = (now - datetime.fromisoformat(started)).total_seconds() / 86400.0 if started else 0.0

    enough_trades = len(trades) >= REQUIRED_TRADES
    enough_days = observed_days >= REQUIRED_DAYS
    gate_passed, gate_reason = gate_verdict(state)

    # Qualification requires ALL THREE: the campaign's own two conditions AND the
    # gate's independent verdict on the exported evidence. A campaign that met its
    # own count while the gate refuses is not qualified, and the report says which
    # of the two said no.
    qualifies = bool(enough_trades and enough_days and gate_passed is True)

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
        # The gate's verdict, reported as it was given. `gate_passed` is None when
        # the gate has not been consulted, which is NOT the same as a refusal.
        "campaign_counts_met": bool(enough_trades and enough_days),
        "gate_consulted": gate_passed is not None,
        "gate_passed": gate_passed,
        "gate_reason": gate_reason,
        "qualifies_release": qualifies,
        "note": (
            "This number can only grow by real time passing. A run that finishes in seconds has "
            "observed seconds, and says so. `qualifies_release` requires the campaign's own "
            "counts AND Gate D's independent verdict on the exported ledger — the campaign does "
            "not certify its own evidence."
        ),
    }


#: The paper broker's own retail spread table (brokers/paper_trading.py).
#: Imported rather than restated so the campaign cannot drift from the broker it
#: is supposed to be modelling.
def _half_spread(symbol: str, mid: float) -> float:
    """Half-spread in PRICE units, the cost of crossing the book once."""
    try:
        from brokers.paper_trading import _DEFAULT_SPREADS, _FALLBACK_SPREAD_PCT

        return float(_DEFAULT_SPREADS.get(symbol, mid * _FALLBACK_SPREAD_PCT))
    except Exception:
        # 7.5 bps is the XAUUSD figure at the prices this platform trades; using a
        # wrong-side default is worse than using none, so it is stated not hidden.
        return mid * 0.00075


def fill_cost(symbol: str, entry_mid: float, exit_mid: float) -> tuple[float, float]:
    """Realistic round-trip cost as a RETURN, and the prices actually filled at.

    The campaign previously assumed entry at the signal bar's close and a flat
    2.5 bps round trip. Both were optimistic:

    * **A market order does not fill at the mid.** It crosses the half-spread, and
      crosses it AGAIN on exit. For XAUUSD the broker's own table puts the
      half-spread at $0.30, so at $4,000 gold a round trip is ~7.5 bps, three times
      the assumed 2.5.
    * **The side decides the direction of the crossing.** A buy fills ABOVE the
      mid and sells back BELOW it, so the cost is a real cost regardless of whether
      the trade won or lost — treating it as a flat subtraction hides that.

    Returns ``(cost_return, entry_half_spread)``.

    WHAT THIS DOES NOT MODEL, stated so it is not mistaken for measured: market
    impact (the broker's sqrt-law term) and fill noise are both omitted. At the
    size this campaign trades, impact is effectively zero but noise is not, so the
    real cost distribution has a wider tail than one number implies. The spread is
    the FLOOR of the cost, not an estimate of it — which is the safe direction for
    a release decision, and the campaign's costs should be read that way.

    One thing this corrected, and it went the OTHER way from what was expected:
    at $4,000 gold the XAUUSD half-spread of $0.30 is 0.75 bps per leg, so a round
    trip is ~1.5 bps — LOWER than the flat 2.5 bps the campaign used to subtract.
    The old figure was conservative on cost and wrong on fill price: it assumed
    entry and exit at the mid, which is a fill nobody gets.
    """
    entry_half = _half_spread(symbol, entry_mid)
    exit_half = _half_spread(symbol, exit_mid)
    # Cost of crossing, both legs, as a fraction of the entry notional.
    cost_return = (entry_half + exit_half) / entry_mid if entry_mid > 0 else 0.0
    return cost_return, entry_half


def crossed_fill(mid: float, half_spread: float, side: str, *, entering: bool) -> float:
    """The price a market order actually gets: always worse than the mid.

    Entering long pays the ask (mid + half); exiting a long sells the bid
    (mid - half). A short is the mirror. Getting this sign wrong turns every
    trade into a cost-free round trip.
    """
    long_side = side == "long"
    pay_above = (long_side and entering) or (not long_side and not entering)
    return mid + half_spread if pay_above else mid - half_spread


def _tick(state: dict[str, Any], bars: list[dict[str, Any]], now: datetime, args: Any, *, dry_run: bool) -> None:
    """Advance the campaign by one bar: close any due position, then decide.

    Exit-before-entry, so a position is never counted twice and the holding period
    is exact. Both branches write to `state["trades"]`, which is the list the gate
    reads — the campaign previously never appended to it, so `trades_recorded` was
    structurally pinned at zero.
    """
    # The symbol is needed for the trade id, the spread lookup and the row. Read it
    # once and default it, rather than reaching into `args` repeatedly: `_tick` is
    # called from tests with a minimal args object, and an AttributeError deep in
    # the trade path would look like a broken campaign rather than a missing field.
    symbol = str(getattr(args, "symbol", None) or "XAUUSD")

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
            # `entry` (the FILL price) is deliberately not read here: everything below
            # is measured from `entry_mid`. Assigning it and never using it is how the
            # gross/cost distinction above gets eroded — the next edit reaches for the
            # obvious name and silently measures P&L from the fill instead of the mid.
            exit_price = float(newest["close"])
            sign = 1.0 if open_trade["side"] == "long" else -1.0
            entry_mid = float(open_trade["entry_mid"])
            cost, _entry_half = fill_cost(str(open_trade.get("symbol") or "XAUUSD"), entry_mid, exit_price)
            # GROSS IS THE MARKET MOVE (mid to mid); COST IS THE CROSSING.
            #
            # These must not both be measured from the fill prices: gross computed
            # fill-to-fill already contains the spread, so subtracting `cost` on top
            # would charge it twice and make a strategy look worse than it is, in a
            # way nobody would notice because the result still "looks conservative".
            # The gate reconciles net = raw - cost; each term has to mean one thing.
            symbol = str(open_trade.get("symbol") or "XAUUSD")
            half = _half_spread(symbol, exit_price)
            # The exit is a market order too: a long sells the bid, a short buys the
            # ask. Recorded for audit, and used to check the cost below.
            exit_fill = crossed_fill(exit_price, half, str(open_trade["side"]), entering=False)
            gross = sign * (exit_price - entry_mid) / entry_mid
            open_trade["exit_price"] = exit_fill
            open_trade["exit_mid"] = exit_price
            open_trade["closed_at"] = bar_at.isoformat()
            # The gate RECOMPUTES net from raw minus cost and refuses a ledger
            # where they do not reconcile. Keeping all three, rather than only
            # the net, is what makes the arithmetic independently checkable.
            # Round raw and cost FIRST, then derive net from the ROUNDED values.
            #
            # `round(gross - cost, 10)` is not equal to
            # `round(gross, 10) - round(cost, 10)` in general: each round moves the
            # value by up to 5e-11 and the gate reconciles to 1e-10. Computing net
            # from the unrounded operands therefore produced ledgers the gate
            # refused with "net return does not reconcile with raw return minus
            # cost" — a real bug, found by an end-to-end test rather than by
            # inspection, on evidence that had already been recorded.
            raw_rounded = round(gross, 10)
            cost_rounded = round(cost, 10)
            open_trade["raw_return"] = raw_rounded
            open_trade["cost_return"] = cost_rounded
            open_trade["net_return"] = round(raw_rounded - cost_rounded, 10)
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
            # `id` is required by the gate: it de-duplicates rows and refuses a
            # ledger with two trades sharing one. Derived from the entry bar so a
            # restart cannot mint a second id for the same position.
            "id": f"fwd-{symbol}-{bar_at.date().isoformat()}",
            "symbol": symbol,
            "side": decision["side"],
            "confidence": decision["confidence"],
            # entry_mid is the market price the decision was made at; entry_price is
            # what the order actually filled at, after crossing the half-spread.
            "entry_mid": decision["close"],
            "entry_price": crossed_fill(
                decision["close"],
                _half_spread(symbol, decision["close"]),
                decision["side"],
                entering=True,
            ),
            "entry_at": bar_at.isoformat(),
            "entry_index": len(state["bar_index"]) - 1,
            "horizon": HORIZON,
            "bars_held": 0,
            "closed_at": None,
            # Which BYTES produced this decision. Without it the ledger cannot
            # bind to an artifact and Gate D refuses it however good it is.
            "model_version": _SCORED_WITH.get("version"),
            "model_sha256": _SCORED_WITH.get("model_sha256"),
        }
    )
    print(
        f"[{now.isoformat()}] OPENED {decision['side']} at {decision['close']} confidence={decision['confidence']:.3f}"
    )


#: Where the exported ledger goes. Gate D reads `trade_evidence.json` next to the
#: model sidecar, so the default is that exact path — an export that lands
#: somewhere the gate does not read is a way of appearing to satisfy it.
DEFAULT_EVIDENCE_OUT = REPO_ROOT / "ml" / "saved_models" / "trade_evidence.json"


#: Which plane produced the fills in the ledger. Owner decision 2026-11-18:
#: "paper now, venue later, same schema" — so this is recorded per ledger and the
#: schema does not change when the plane does.
EVIDENCE_PLANE_PAPER = "paper_broker"
EVIDENCE_PLANE_VENUE = "venue_practice"

#: Gate D's realised kinds. A paper ledger and a venue ledger are BOTH realised,
#: but they are not the same strength of evidence, so the plane is recorded
#: separately rather than being inferred from the kind. `ml.verify_model` accepts
#: both; a reader can tell them apart, which is the point.
_ACCEPTED_PLANES = (EVIDENCE_PLANE_PAPER, EVIDENCE_PLANE_VENUE)


def resolve_evidence_plane(state: dict[str, Any]) -> tuple[str, str]:
    """Which plane the recorded trades came from, and why it is that one.

    The trades in `state` are paper-broker fills: the campaign decides and the
    position is opened against the internal broker, with no order leaving the
    building. Callers may hand in venue fills later; until they do, declaring
    `venue_practice` must be REFUSED rather than trusted, because the whole value
    of the label is that it cannot be set by the party being judged.

    Returns ``(plane, reason)``.
    """
    declared = state.get("evidence_plane")
    if declared is None:
        return EVIDENCE_PLANE_PAPER, "no plane declared; the campaign fills against the paper broker"
    if declared not in _ACCEPTED_PLANES:
        raise SystemExit(f"REFUSING to export: evidence_plane {declared!r} is not one of {_ACCEPTED_PLANES}")
    if declared == EVIDENCE_PLANE_VENUE:
        venue_proof = state.get("venue_evidence") or {}
        if not (venue_proof.get("account_type") == "practice" and venue_proof.get("order_ids")):
            raise SystemExit(
                "REFUSING to export: the ledger declares venue_practice fills, but no venue "
                "proof is attached (need account_type='practice' and a non-empty order_ids "
                "list). A plane label that the exporter can set at will is worth nothing — "
                "see docs/VENUE_EVIDENCE.toml and scripts/record_venue_evidence.py."
            )
        return EVIDENCE_PLANE_VENUE, f"venue proof: {len(venue_proof['order_ids'])} order id(s)"
    return (
        EVIDENCE_PLANE_PAPER,
        "the campaign fills against the internal paper broker; no order was sent to a venue",
    )


def build_evidence(state: dict[str, Any]) -> dict[str, Any]:
    """The campaign's realised trades in Gate D's schema.

    Written to be consumed by `ml.verify_model.validate_trade_evidence`:
    every row carries ``id``, ``raw_return``, ``cost_return`` and ``net_return``
    with ``raw - cost == net``; every row carries the digest of the bytes that
    produced it; and the document binds that digest at top level.

    Refuses rather than emitting a document that cannot bind. A ledger whose rows
    come from two different models is not evidence of either, and the gate would
    correctly reject it — but only after someone waited months for it.
    """
    trades: list[dict[str, Any]] = state.get("trades") or []
    closed = [t for t in trades if t.get("closed_at")]

    digests = {t.get("model_sha256") for t in closed}
    if None in digests:
        raise SystemExit(
            "REFUSING to export: at least one trade does not record the model digest it was "
            "scored with. A ledger that cannot bind to an artifact cannot qualify a model, "
            "however many trades it holds."
        )
    if len(digests) > 1:
        raise SystemExit(
            "REFUSING to export: the campaign's trades were produced by more than one model "
            f"({sorted(d for d in digests if d)}). One ledger cannot be evidence of two "
            "artifacts. Export per-model, or start a fresh campaign for the new artifact."
        )
    if not digests:
        raise SystemExit("REFUSING to export: no closed trades to export")

    digest = digests.pop()
    plane, plane_reason = resolve_evidence_plane(state)
    symbols = sorted({str(t.get("symbol") or "XAUUSD") for t in closed})

    rows_by_symbol: dict[str, list[dict[str, Any]]] = {symbol: [] for symbol in symbols}
    seen: set[tuple[str, str]] = set()
    for trade in sorted(closed, key=lambda t: t["closed_at"]):
        symbol = str(trade.get("symbol") or "XAUUSD")
        row_id = str(trade["id"])
        if (symbol, row_id) in seen:
            raise SystemExit(f"REFUSING to export: duplicate trade id {row_id} for {symbol}")
        seen.add((symbol, row_id))

        raw = float(trade["raw_return"])
        cost = float(trade["cost_return"])
        net = float(trade["net_return"])
        # Compare AFTER rounding, because the gate compares what it reads.
        if abs(round(raw, 10) - round(cost, 10) - round(net, 10)) > 1e-10:
            raise SystemExit(f"REFUSING to export: trade {row_id} does not reconcile — {raw} - {cost} != {net}")
        if cost < 0:
            raise SystemExit(f"REFUSING to export: trade {row_id} has negative cost {cost}")

        rows_by_symbol[symbol].append(
            {
                "id": row_id,
                "bar": trade["closed_at"],
                "entry_at": trade.get("entry_at"),
                "direction": trade["side"],
                "confidence": trade.get("confidence"),
                "entry_price": trade.get("entry_price"),
                "exit_price": trade.get("exit_price"),
                "raw_return": round(raw, 10),
                "cost_return": round(cost, 10),
                # Derived from the rounded pair, for the same reason as above. The
                # export is the last chance to catch this; a ledger that fails to
                # reconcile is refused by the gate but only AFTER the wait.
                "net_return": round(round(raw, 10) - round(cost, 10), 10),
            }
        )

    returns = [row["net_return"] for rows in rows_by_symbol.values() for row in rows]
    import math as _math

    mean = sum(returns) / len(returns)
    try:
        dispersion = statistics.stdev(returns)
    except statistics.StatisticsError:
        dispersion = 0.0
    sharpe = (mean / dispersion * ANNUALISATION_FACTOR) if dispersion > 0 else float("nan")

    return {
        # Not "realized_paper_trades" until the gate actually validates it: an
        # exporter that pre-labels its own output qualifying is exactly the
        # substitution this module exists to refuse. This label IS in the gate's
        # REALIZED_EVIDENCE_KINDS, because these ARE forward paper fills, but the
        # verdict is the gate's to give, not this file's.
        "evidence_kind": "realized_paper_trades",
        # WHICH PLANE produced these fills, recorded so a later swap to venue fills
        # does not silently change what the same schema means.
        "evidence_plane": plane,
        "evidence_plane_reason": plane_reason,
        "model_sha256": digest,
        "model_version": state.get("model_version"),
        "exported_at": _now().isoformat(),
        "campaign_kind": state.get("campaign_kind"),
        "campaign_started_at": state.get("started_at"),
        "campaign_days_observed": round(_campaign_days(state), 3),
        "annualization_factor": ANNUALISATION_FACTOR,
        "horizon": HORIZON,
        "symbols": [{"symbol": symbol, "trades": rows_by_symbol[symbol]} for symbol in symbols],
        "summary": {
            "n_trades": len(returns),
            "mean_net_return": round(mean, 10) if returns else None,
            "sharpe": round(sharpe, 6) if _math.isfinite(sharpe) else None,
            "sharpe_se": (
                round(_math.sqrt((1 + 0.5 * sharpe**2) / len(returns)), 6)
                if returns and _math.isfinite(sharpe)
                else None
            ),
        },
        "note": (
            "REALIZED FORWARD PAPER TRADES. Each row was produced by the model whose sha256 "
            "appears above, on a bar that closed after the campaign started. No order was "
            "sent to a venue; these are paper fills. Whether this meets the gate is for "
            "ml/verify_model.py to decide from these bytes."
        ),
    }


def _campaign_days(state: dict[str, Any]) -> float:
    started = state.get("started_at")
    if not started:
        return 0.0
    try:
        return (_now() - datetime.fromisoformat(started)).total_seconds() / 86400.0
    except (TypeError, ValueError):
        return 0.0


def export_evidence(state: dict[str, Any], out: Path) -> int:
    """Write the ledger, then VERIFY it with the gate's own validator.

    The second step is the point. Writing a file the gate will reject is worse
    than not writing it, because a file at that path reads as evidence. So the
    export runs `validate_trade_evidence` on what it just wrote and reports the
    gate's verdict, without inventing one.
    """
    document = build_evidence(state)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(document, indent=2) + "\n")
    tmp.replace(out)
    print(f"wrote {out}")

    try:
        from ml.verify_model import validate_trade_evidence
    except Exception as exc:  # pragma: no cover
        print(f"could not import the gate's validator to verify the export: {exc}")
        return 1

    passed, reason, metrics = validate_trade_evidence(
        out,
        document["model_sha256"],
        require_realized=True,
        expected_horizon=document["horizon"],
    )
    print()
    print("Gate D validation of the exported ledger:")
    print(f"  passed : {passed}")
    print(f"  reason : {reason}")
    if metrics:
        print(f"  metrics: {metrics}")
    if not passed:
        # Not an error in the export. The gate refusing is the correct outcome and
        # must be reported, not smoothed over.
        print()
        print("  The gate did not accept this ledger. That is the gate working: the")
        print("  export is a faithful record, not a claim of qualification.")
    return 0


#: A campaign may have exactly one writer. Two service instances sharing a state
#: file interleave read-modify-write and each overwrites the other's ticks, so the
#: observations silently disappear and both processes report a shorter campaign
#: than actually ran. Nothing in the file prevents that on its own, because both
#: readers see a valid file.
class CampaignLock:
    """An exclusive, non-blocking lock on the state file's directory.

    Uses ``flock`` on a dedicated lock file. Non-blocking on purpose: a second
    instance should FAIL LOUDLY at start-up, not wait quietly to take over.
    """

    def __init__(self, state_path: Path) -> None:
        self.path = state_path.with_suffix(state_path.suffix + ".lock")
        self._handle = None

    def __enter__(self) -> CampaignLock:
        import fcntl

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = open(self.path, "a+")
        try:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._handle.seek(0)
            holder = self._handle.read().strip() or "another process"
            self._handle.close()
            self._handle = None
            raise SystemExit(
                f"REFUSING to start: {self.path} is locked by {holder}.\n"
                "A second campaign against the same state file would interleave writes and "
                "silently lose observations. Stop the other instance first."
            ) from None
        import os

        self._handle.seek(0)
        self._handle.truncate()
        self._handle.write(f"pid={os.getpid()} since={_now().isoformat()}\n")
        self._handle.flush()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        if self._handle is None:
            return
        import fcntl

        try:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        finally:
            self._handle.close()
            self._handle = None


def _install_stop_handlers() -> dict[str, bool]:
    """Turn SIGINT/SIGTERM into a flag so the loop can save before exiting."""
    import signal

    flag = {"requested": False}

    def _request(signum, frame):
        flag["requested"] = True

    for name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, name, None)
        if sig is not None:
            # not the main thread; the loop still checks the flag
            with contextlib.suppress(ValueError, OSError):
                signal.signal(sig, _request)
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
        "--export-evidence",
        nargs="?",
        const=str(DEFAULT_EVIDENCE_OUT),
        default=None,
        help="export closed trades to Gate D's schema, then validate them with the gate (optionally to a path)",
    )
    parser.add_argument(
        "--forever",
        action="store_true",
        help="run until stopped (the mode a release campaign uses); state is saved after every tick",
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
    # Held for the life of the process, including every save. `--dry-run` takes no
    # lock because it writes nothing.
    if args.dry_run:
        return _run(args, path)

    with CampaignLock(path):
        return _run(args, path)


def _run(args: Any, path: Path) -> int:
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

    if args.export_evidence:
        export_path = Path(args.export_evidence)
        code = export_evidence(state, export_path)
        if code == 0:
            try:
                state["_evidence_out"] = str(export_path)
                state["_evidence_digest"] = json.loads(export_path.read_text())["model_sha256"]
            except Exception as exc:
                # The evidence file was written; only the digest echo into the summary is
                # lost. Say so instead of dropping it silently.
                print(f"note: could not read the evidence digest back from {export_path}: {exc}", file=sys.stderr)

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
        + ("This campaign has not produced release evidence." if not summary["qualifies_release"] else "Both bars met.")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
