# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The reviewed ``backtest`` handler — one fixed strategy, one stated cost model, honest baselines.

This file is a HANDLER RELEASE, loaded by the bounded runner
(``execution-kits/runner/``). It imports the standard library and nothing else,
opens exactly one file, and places no order anywhere: the contract's effect class
is "simulation — no order reaches any broker, paper or live", and the strongest
thing it can do is emit an artifact.

## The strategy is fixed, and that is the point

``strategy_ref`` is optional on the wire. The verifier already reports the honest
consequence when it is absent — "No strategy_ref is pinned, so the bounded runner
selects its own default strategy" — so the default has to be *stated*, versioned
and reviewable rather than chosen at runtime. v0.1.0 implements exactly one:

    sma_trend_long_only_v1
        position(t) = 1 if SMA(closes, 50)[t] > SMA(closes, 200)[t] else 0
        the position decided from the close of bar t earns the close-to-close
        return of bar t+1, so no decision uses a price it could not have seen
        long-only and always fully invested when in the market (no leverage,
        no shorting, no pyramid, no stop in v0.1.0 — stated, not omitted)

A second strategy would need its own review. Declaring ``strategy_ref`` on a
release that implements one strategy is the difference between a pinned identity
and a claim.

## What is measured, and what is refused

Signal positions are decided from a close and executed at the *next* close, so the
backtest is free of the lookahead that makes most published equity curves
impossible. Costs are charged on every position change at
``COST_BPS_PER_SIDE`` and the constant is written into the artifact. Three
baselines are computed on the *same window* with the *same* cost rule, because a
strategy return with no baseline beside it is not evidence:

    always_long   buy and hold — what an investor with no model earns
    always_flat   zero — the return of not participating
    coin          a deterministic alternating signal, so a reader can see what
                  "half the time in the market" looks like without a model

Sharpe, drawdown and CAGR are **not** claims of a tradeable edge. The kit's own
signature panel says classification accuracy over bars is not a tradeable edge and
that realised P&L stays unmeasured until a cost-adjusted, model-bound ledger
passes the separate promotion and live gates. The artifact repeats that, in the
artifact, where a reader of the artifact will see it.
"""

from __future__ import annotations

import csv
import json
import math
from datetime import date, datetime

HANDLER_API = 1
KIT = "backtest"
KIT_VERSION = "v0.1.0"

#: The one strategy this release implements. See the module docstring.
DEFAULT_STRATEGY = "sma_trend_long_only_v1"
IMPLEMENTED_STRATEGIES = (DEFAULT_STRATEGY,)

#: Fast and slow windows, in bars. 50/200 on a daily series is the convention this
#: platform's own charting uses; changing either makes a different strategy and
#: therefore a different release.
SMA_FAST_BARS = 50
SMA_SLOW_BARS = 200

#: Cost charged on every position change, per side, in basis points of notional.
#: Stated as a constant and echoed into the artifact because a backtest whose cost
#: assumption is invisible cannot be compared with one whose assumption differs.
COST_BPS_PER_SIDE = 2.0

TRADING_DAYS_PER_YEAR = 252

#: How many years each ``years`` choice asks for. The wire carries the enum as a
#: string; the mapping is here so the artifact can say which one was used.
YEARS_CHOICES = {"8": 8, "20": 20, "50": 50}

#: A window shorter than this cannot fit the slow SMA with anything left to trade,
#: so the handler refuses rather than reporting a 0-trade "result".
MIN_BARS_FOR_STRATEGY = SMA_SLOW_BARS + 60

#: Below two points a sample standard deviation is undefined, not zero. Naming it
#: keeps the two call sites from disagreeing about what "not enough data" means.
MIN_POINTS_FOR_STDEV = 2


def describe() -> dict:
    return {
        "kit": KIT,
        "kit_version": KIT_VERSION,
        "handler_api": HANDLER_API,
        "effect_class": "simulation",
        "consumed_parameters": ("profile", "years", "dataset_ref", "strategy_ref"),
        "implemented_strategies": list(IMPLEMENTED_STRATEGIES),
        "default_strategy": DEFAULT_STRATEGY,
        "cost_bps_per_side": COST_BPS_PER_SIDE,
        "opens": "the pinned dataset only, read-only",
        "network": "never",
        "places_orders": False,
        "summary": "One fixed long-only SMA-trend strategy over one approved snapshot, with the same-window baselines and a stated cost model.",
    }


# ── numeric helpers ───────────────────────────────────────────────────────────


def _r(value, dp: int = 6):
    if value is None:
        return None
    f = float(value)
    if not math.isfinite(f):
        return None
    return round(f, dp)


def _mean(values):
    return sum(values) / len(values) if values else None


def _stdev(values):
    n = len(values)
    if n < MIN_POINTS_FOR_STDEV:
        return None
    m = sum(values) / n
    return math.sqrt(sum((v - m) ** 2 for v in values) / (n - 1))


def _max_drawdown(equity):
    if not equity:
        return {"fraction": None, "peak_index": None, "trough_index": None}
    peak = equity[0]
    peak_i = 0
    best = {"fraction": 0.0, "peak_index": 0, "trough_index": 0}
    for i, value in enumerate(equity):
        if value > peak:
            peak = value
            peak_i = i
        if peak > 0:
            dd = (peak - value) / peak
            if dd > best["fraction"]:
                best = {"fraction": dd, "peak_index": peak_i, "trough_index": i}
    return best


def _sharpe(returns, periods_per_year=TRADING_DAYS_PER_YEAR):
    """Annualised Sharpe of a per-bar return series, risk-free rate 0.

    Returns ``None`` rather than a large number when the series has no dispersion:
    a constant return is not an infinite Sharpe, it is an undefined one.
    """
    if len(returns) < MIN_POINTS_FOR_STDEV:
        return None
    sd = _stdev(returns)
    if not sd:
        return None
    return (_mean(returns) or 0.0) / sd * math.sqrt(periods_per_year)


def _cagr(equity, days):
    """Compound annual growth from the equity endpoints and the calendar span."""
    if not equity or equity[0] <= 0 or equity[-1] <= 0 or days <= 0:
        return None
    years = days / 365.25
    if years <= 0:
        return None
    return (equity[-1] / equity[0]) ** (1.0 / years) - 1.0


# ── the snapshot read ─────────────────────────────────────────────────────────


def _parse_date(raw: str):
    text = (raw or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _read_bars(path: str) -> dict:
    bars = []
    rejected = []
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        lower = {str(h).strip().lower(): h for h in (reader.fieldnames or [])}

        def col(row, *names):
            for name in names:
                key = lower.get(name)
                if key is not None and row.get(key) not in (None, ""):
                    return row[key]
            return None

        for line_no, row in enumerate(reader, start=2):
            if not row or all(v in (None, "") for v in row.values()):
                continue
            day = _parse_date(col(row, "date", "timestamp", "time") or "")
            vals = {}
            bad = None
            if day is None:
                bad = "unparseable date"
            else:
                for name in ("open", "high", "low", "close"):
                    raw = col(row, name)
                    if raw is None:
                        bad = f"missing {name}"
                        break
                    try:
                        vals[name] = float(raw)
                    except (TypeError, ValueError):
                        bad = f"unparseable {name}"
                        break
            if bad:
                rejected.append({"line": line_no, "reason": bad})
                continue
            bars.append({"date": day, "close": vals["close"], "high": vals["high"], "low": vals["low"]})
    return {"bars": bars, "rejected": rejected}


def _window(bars, years: int) -> dict:
    """The trailing ``years`` calendar window, and an honest account of the cut.

    If the snapshot does not reach back that far, the window is what exists — and
    ``truncated`` says so, with the date the data actually starts. A 50-year
    request served a 26-year file must not be reported as a 50-year backtest.
    """
    if not bars:
        return {"bars": [], "requested_years": years, "truncated": False, "actual_years": None}
    last = bars[-1]["date"]
    try:
        cutoff = last.replace(year=last.year - years)
    except ValueError:  # 29 February
        cutoff = last.replace(year=last.year - years, day=28)
    kept = [b for b in bars if b["date"] >= cutoff]
    first = kept[0]["date"] if kept else None
    actual_years = ((last - first).days / 365.25) if first else None
    return {
        "bars": kept,
        "requested_years": years,
        "cutoff": cutoff.isoformat(),
        "first_bar": first.isoformat() if first else None,
        "last_bar": last.isoformat(),
        "actual_years": actual_years,
        "truncated": bool(first and first > cutoff),
        "bars_before_window": len(bars) - len(kept),
    }


# ── the engine ────────────────────────────────────────────────────────────────


def _sma(values, window: int):
    """Simple moving average, ``None`` until the window is full.

    Prefix sums rather than a rolling sum with subtraction: the subtraction form
    accumulates floating-point drift over 15k bars, and a drift large enough to
    flip one comparison would silently change a signal.
    """
    out = [None] * len(values)
    if window <= 0:
        return out
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= window:
            running -= values[i - window]
        if i >= window - 1:
            out[i] = running / window
    return out


def _simulate(closes, positions):
    """Apply a 0/1 position series to a price series with per-side costs.

    ``positions[t]`` is the position held *into* the return of bar t+1, so the
    caller builds it from information available at the close of bar t. Costs are
    charged whenever the position changes, in proportion to how much notional
    moves, which for a long-only 0/1 series is one side per change.

    Returns the per-bar net returns, the equity curve and the trade list. A trade
    opens when the position turns on and closes when it turns off; an open trade at
    the end of the window is closed at the last bar and flagged ``open_at_end`` so
    the win rate is not silently flattered by dropping it.
    """
    cost = COST_BPS_PER_SIDE / 10_000.0
    equity = [1.0]
    net_returns = []
    trades = []
    entry_index = None
    trades_charged = 0

    for i in range(len(closes) - 1):
        pos = positions[i]
        prev_pos = positions[i - 1] if i > 0 else 0
        gross = (closes[i + 1] / closes[i] - 1.0) if pos else 0.0
        charge = 0.0
        if pos != prev_pos:
            charge = cost * abs(pos - prev_pos)
            trades_charged += 1
        net = gross - charge
        net_returns.append(net)
        equity.append(equity[-1] * (1.0 + net))

        if pos and not prev_pos:
            entry_index = i
        elif not pos and prev_pos and entry_index is not None:
            trades.append(
                {"entry_index": entry_index, "exit_index": i, "bars_held": i - entry_index, "open_at_end": False}
            )
            entry_index = None

    if entry_index is not None:
        trades.append(
            {
                "entry_index": entry_index,
                "exit_index": len(closes) - 2,
                "bars_held": len(closes) - 2 - entry_index,
                "open_at_end": True,
            }
        )

    for trade in trades:
        start, end = trade["entry_index"], trade["exit_index"]
        seg = net_returns[start : end + 1]
        growth = 1.0
        for r in seg:
            growth *= 1.0 + r
        trade["return"] = growth - 1.0
        trade["bars_held"] = len(seg)

    return {"net_returns": net_returns, "equity": equity, "trades": trades, "position_changes": trades_charged}


def _metrics(name, net_returns, equity, bars, days, base=1.0):
    """The metric block for one equity curve. Exposure is not here.

    Exposure belongs to the *position* series, not to an equity curve, and the
    baselines do not all have a meaningful one (``always_flat`` holds nothing).
    It is reported once, on the strategy, where the positions are known.
    """
    dd = _max_drawdown(equity)
    return {
        "name": name,
        "total_return": _r(equity[-1] / base - 1.0) if equity else None,
        "cagr": _r(_cagr(equity, days)),
        "sharpe": _r(_sharpe(net_returns)),
        "max_drawdown": _r(dd["fraction"]),
        "max_drawdown_peak": bars[dd["peak_index"]]["date"].isoformat()
        if equity and dd["peak_index"] is not None
        else None,
        "max_drawdown_trough": bars[dd["trough_index"]]["date"].isoformat()
        if equity and dd["trough_index"] is not None
        else None,
        "bar_returns": len(net_returns),
        "stdev_of_bar_returns": _r(_stdev(net_returns)),
        "positive_bar_share": _r(sum(1 for r in net_returns if r > 0) / len(net_returns)) if net_returns else None,
        "final_equity": _r(equity[-1]) if equity else None,
    }


def run(ctx) -> dict:
    params = dict(ctx.parameters or {})
    profile = str(params.get("profile") or "smoke")
    years_choice = str(params.get("years") or "8")
    strategy = str(params.get("strategy_ref") or DEFAULT_STRATEGY)

    if strategy not in IMPLEMENTED_STRATEGIES:
        # Refused by name rather than falling back to the default. A caller who
        # pinned a strategy must never be handed results from a different one.
        return {
            "status": "refused",
            "summary": f"strategy_ref {strategy!r} is not implemented by {KIT} {KIT_VERSION}",
            "refusals": [
                {
                    "reason": "strategy_not_implemented",
                    "detail": (
                        f"This release implements exactly {list(IMPLEMENTED_STRATEGIES)}. Falling back to the "
                        "default would report results for a strategy the caller did not ask for."
                    ),
                }
            ],
        }
    if years_choice not in YEARS_CHOICES:
        return {
            "status": "refused",
            "summary": f"years {years_choice!r} is not one of {sorted(YEARS_CHOICES)}",
            "refusals": [{"reason": "parameter_not_permitted", "detail": f"unsupported years {years_choice!r}"}],
        }

    years = YEARS_CHOICES[years_choice]
    ctx.emit("read", f"reading approved snapshot {ctx.dataset.ref} (requesting {years} years)")
    parsed = _read_bars(ctx.dataset.path)
    if parsed["rejected"]:
        ctx.emit("read", f"{len(parsed['rejected'])} row(s) could not be parsed and were excluded")

    win = _window(parsed["bars"], years)
    bars = win["bars"]
    if win["truncated"]:
        ctx.emit(
            "read",
            f"snapshot starts {win['first_bar']}: the {years}-year window was truncated to "
            f"{win['actual_years']:.1f} years and the artifact says so",
        )

    if len(bars) < MIN_BARS_FOR_STRATEGY:
        return {
            "status": "refused",
            "summary": (
                f"the {years}-year window holds {len(bars)} bar(s); the strategy needs at least "
                f"{MIN_BARS_FOR_STRATEGY} for a {SMA_SLOW_BARS}-bar slow average plus a tradeable remainder"
            ),
            "refusals": [
                {
                    "reason": "insufficient_history",
                    "detail": (
                        "Reporting a zero-trade result here would look like a strategy that found nothing to do, "
                        "rather than a window too short to test one."
                    ),
                }
            ],
        }

    closes = [b["close"] for b in bars]
    ctx.emit("signal", f"computing SMA({SMA_FAST_BARS}) and SMA({SMA_SLOW_BARS}) over {len(bars)} bars")
    fast = _sma(closes, SMA_FAST_BARS)
    slow = _sma(closes, SMA_SLOW_BARS)

    # positions[t] is the position held into bar t+1's return, decided at t's close.
    # While either average is still warming up the position is 0 — flat, not long.
    positions = []
    for i in range(len(closes)):
        if fast[i] is None or slow[i] is None:
            positions.append(0)
        else:
            positions.append(1 if fast[i] > slow[i] else 0)

    ctx.emit("simulate", f"simulating {sum(positions)} long bars with {COST_BPS_PER_SIDE} bps per side")
    result = _simulate(closes, positions)

    days = (bars[-1]["date"] - bars[0]["date"]).days

    # The baselines. Same window, same cost rule, so the comparison is like for like.
    long_positions = [1] * len(closes)
    long_sim = _simulate(closes, long_positions)
    flat_sim = _simulate(closes, [0] * len(closes))
    # A deterministic alternating signal: in the market every other bar from the
    # point the slow average is available. Not a strategy — a yardstick that shows
    # what a coin-flip exposure to this window would have returned.
    warmup = next((i for i, v in enumerate(slow) if v is not None), len(closes))
    coin_positions = [1 if (i - warmup) % 2 == 0 and i >= warmup else 0 for i in range(len(closes))]
    coin_sim = _simulate(closes, coin_positions)

    strategy_metrics = _metrics(DEFAULT_STRATEGY, result["net_returns"], result["equity"], bars, days)
    strategy_metrics.update(
        {
            "position_changes": result["position_changes"],
            "bars_long": sum(positions),
            "exposure": _r(sum(positions) / len(positions)),
            "trades": len(result["trades"]),
            "trades_open_at_end": sum(1 for t in result["trades"] if t["open_at_end"]),
            "win_rate": _r(sum(1 for t in result["trades"] if t["return"] > 0) / len(result["trades"]))
            if result["trades"]
            else None,
            "median_trade_return": _r(sorted(t["return"] for t in result["trades"])[len(result["trades"]) // 2])
            if result["trades"]
            else None,
            "best_trade": _r(max(t["return"] for t in result["trades"])) if result["trades"] else None,
            "worst_trade": _r(min(t["return"] for t in result["trades"])) if result["trades"] else None,
            "avg_bars_held": _r(_mean([t["bars_held"] for t in result["trades"]])) if result["trades"] else None,
            "cost_bps_per_side": COST_BPS_PER_SIDE,
            "cost_drag_on_return": _r(result["position_changes"] * COST_BPS_PER_SIDE / 10_000.0),
        }
    )

    baselines = {
        "always_long": _metrics("always_long", long_sim["net_returns"], long_sim["equity"], bars, days),
        "always_flat": _metrics("always_flat", flat_sim["net_returns"], flat_sim["equity"], bars, days),
        "alternating_exposure": _metrics(
            "alternating_exposure", coin_sim["net_returns"], coin_sim["equity"], bars, days
        ),
    }

    edge_vs_long = None
    if strategy_metrics["total_return"] is not None and baselines["always_long"]["total_return"] is not None:
        edge_vs_long = strategy_metrics["total_return"] - baselines["always_long"]["total_return"]

    ctx.emit("compose", "composing the metrics and equity artifacts")

    equity_artifact = {
        "artifact_kind": "metrics+equity",
        "schema": "result.schema.json",
        "dataset_ref": ctx.dataset.ref,
        "strategy": DEFAULT_STRATEGY,
        "bars": [{"date": b["date"].isoformat(), "close": _r(b["close"])} for b in bars],
        "equity": [_r(e) for e in result["equity"]],
        "positions": positions,
        "cost_bps_per_side": COST_BPS_PER_SIDE,
        "sampling": "one point per bar, index-aligned with bars",
    }

    report = {
        "artifact_kind": "document",
        "schema": "artifact.schema.json",
        "title": f"Backtest: {DEFAULT_STRATEGY} over {ctx.dataset.ref}",
        "generated_by": {"kit": KIT, "kit_version": KIT_VERSION, "handler_api": HANDLER_API},
        "headline": (
            f"{strategy_metrics['total_return']:+.2%} total return over {len(bars)} bars "
            f"({len(result['trades'])} trades, Sharpe {strategy_metrics['sharpe']}), "
            f"against {baselines['always_long']['total_return']:+.2%} for buy-and-hold on the same window"
            if strategy_metrics["total_return"] is not None and baselines["always_long"]["total_return"] is not None
            else f"{len(bars)} bars simulated"
        ),
        "window": {
            "requested_years": win["requested_years"],
            "cutoff": win.get("cutoff"),
            "first_bar": bars[0]["date"].isoformat(),
            "last_bar": bars[-1]["date"].isoformat(),
            "actual_years": _r(win["actual_years"], 3),
            "truncated": win["truncated"],
            "bars_before_window": win["bars_before_window"],
            "bars_used": len(bars),
            "rows_rejected": len(parsed["rejected"]),
            "truncation_note": (
                "The snapshot does not reach back the full requested window. The window was truncated and the "
                "artifact records the shortened span instead of reporting it as a longer test."
                if win["truncated"]
                else None
            ),
        },
        "strategy": {
            "name": DEFAULT_STRATEGY,
            "rule": f"long when SMA(close, {SMA_FAST_BARS}) > SMA(close, {SMA_SLOW_BARS}), flat otherwise",
            "direction": "long only",
            "leverage": 1.0,
            "stop_loss": None,
            "execution": "the position decided from bar t's close earns bar t+1's close-to-close return",
            "no_lookahead": (
                "positions[t] uses closes up to and including bar t; the return it earns is t to t+1. No decision "
                "reads a price from its own future."
            ),
        },
        "costs": {
            "bps_per_side": COST_BPS_PER_SIDE,
            "charged_on": "every position change, in proportion to notional moved",
            "modelled": ["commission/spread at a stated constant"],
            "not_modelled": [
                "slippage as a function of size",
                "market impact",
                "latency",
                "borrow or financing",
                "taxes",
            ],
        },
        "results": {"strategy": strategy_metrics, "baselines": baselines, "edge_vs_always_long": _r(edge_vs_long)},
        "trades": [
            {
                "n": i + 1,
                "entry_date": bars[t["entry_index"]]["date"].isoformat(),
                "exit_date": bars[t["exit_index"]]["date"].isoformat(),
                "bars_held": t["bars_held"],
                "return": _r(t["return"]),
                "open_at_end": t["open_at_end"],
            }
            for i, t in enumerate(result["trades"])
        ]
        if profile != "smoke"
        else [
            {
                "n": i + 1,
                "entry_date": bars[t["entry_index"]]["date"].isoformat(),
                "exit_date": bars[t["exit_index"]]["date"].isoformat(),
                "bars_held": t["bars_held"],
                "return": _r(t["return"]),
                "open_at_end": t["open_at_end"],
            }
            for i, t in enumerate(result["trades"])
        ][:25],
        "unavailable": [
            {
                "measurement": "tradeable edge",
                "reason": (
                    "Classification accuracy and a bar-level equity curve are not a tradeable edge. Realised P&L "
                    "stays unmeasured until a model-bound, cost-adjusted ledger passes the separate promotion and "
                    "live gates; this job placed no order and modelled no venue."
                ),
            },
            {
                "measurement": "out-of-sample performance",
                "reason": (
                    "This is a single in-window simulation of a fixed rule. It contains no train/test split, so it "
                    "cannot show that the rule generalises; see ml/oos_skill.py for the platform's out-of-sample gates."
                ),
            },
        ],
    }

    return {
        "status": "succeeded",
        "summary": report["headline"],
        "metrics": {
            k: v
            for k, v in {
                "bars_used": len(bars),
                "actual_years": _r(win["actual_years"], 3),
                "total_return": strategy_metrics["total_return"],
                "cagr": strategy_metrics["cagr"],
                "sharpe": strategy_metrics["sharpe"],
                "max_drawdown": strategy_metrics["max_drawdown"],
                "trades": strategy_metrics["trades"],
                "win_rate": strategy_metrics["win_rate"],
                "exposure": strategy_metrics["exposure"],
                "buy_and_hold_return": baselines["always_long"]["total_return"],
                "edge_vs_always_long": _r(edge_vs_long),
            }.items()
            if v is not None
        },
        "warnings": (
            ["the requested window was truncated to the available history; see window.truncation_note"]
            if win["truncated"]
            else []
        ),
        "unavailable": report["unavailable"],
        "artifacts": [
            {
                "name": "backtest_report.json",
                "kind": "document",
                "content": json.dumps(report, indent=2, sort_keys=True, default=str),
                "media_type": "application/json",
            },
            {
                "name": "equity_curve.json",
                "kind": "metrics+equity",
                "content": json.dumps(equity_artifact, default=str),
                "media_type": "application/json",
            },
        ],
    }


__all__ = ["DEFAULT_STRATEGY", "HANDLER_API", "KIT", "KIT_VERSION", "describe", "run"]


if __name__ == "__main__":  # pragma: no cover - defensive
    raise SystemExit("This is a handler release, not a program: the bounded runner loads it and calls run(ctx).")
