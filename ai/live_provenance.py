#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Where a price came from, carried with the price.

Why this exists
===============
`data/real_time_price_engine.py` falls back, as a last resort, to filling an
OHLCV request with synthetic bars at one static price. The endpoint is honest
about this — `/api/trading/ohlcv/{symbol}` returns ``source: "bundled_history",
historical_only: true`` for bundled history — but that provenance stopped at the
route. `ai/departments/assistant_ops.py:market_chart` copies only
``timestamp/open/high/low/close`` out of each bar, so the model (and the operator
reading its answer) saw bars with no indication of where they came from.

That is the shape of the defect this project keeps finding: a flag recorded
accurately somewhere upstream, dropped before the decision that needs it.

What this module does
=====================
A single vocabulary for provenance plus one rule for combining it, so that a
caller cannot accidentally *improve* the provenance of its inputs. The
combination is deliberately pessimistic:

    synthetic  combined with anything  ->  synthetic
    derived    combined with real      ->  derived
    real       +  real                 ->  real

An agent that reads a synthetic price and a real one and then reasons over both
has not produced a real result, and this is where that stops being a matter of
commentary.

Nothing here decides whether to trade. It makes the question answerable, and it
is what the P1-7 governed-task evidence records for every observation.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

#: Strongest first. Index is used to combine, so the order is the rule.
_SYNTHETIC = "synthetic"
_DERIVED = "derived"
_REAL = "real"
_UNKNOWN = "unknown"

#: What a source may declare itself to be.
SOURCES = frozenset({"live_feed", "bundled_history", "paper_broker_synthetic", "derived", "unknown"})

#: The provenance class of each declared source.
_SOURCE_CLASS = {
    "live_feed": _REAL,
    "bundled_history": _DERIVED,  # real prices, but historical rather than current
    "paper_broker_synthetic": _SYNTHETIC,
    "derived": _DERIVED,
    "unknown": _UNKNOWN,
}

#: Server-side wording that means "this did not come from a live feed".
_SYNTHETIC_MARKERS = ("synthetic", "simulated", "mock", "static price")


def classify(source: str | None, *, historical_only: bool = False) -> str:
    """The provenance class of one observation.

    ``live_feed`` is the only source that counts as real-and-current. A
    bundled history is real data but not a live price, so it is ``derived``:
    using it for a current-price answer is the stale-value defect, and
    ``historical_only`` is the flag that says so.
    """
    key = (source or "").strip().lower()
    if any(marker in key for marker in _SYNTHETIC_MARKERS):
        return _SYNTHETIC
    if key == "live_feed":
        # A live feed whose bars are marked historical is historical data: the
        # source is honest, the timestamps are old, so it is not a live price.
        return _DERIVED if historical_only else _REAL
    return _SOURCE_CLASS.get(key, _UNKNOWN)


def combine(classes: Iterable[str]) -> str:
    """The provenance of a result built from observations of these classes.

    Pessimistic by construction: any synthetic input makes the whole synthetic,
    and any unknown input means the result is not real. A single real input
    never lifts a mixed set to real.
    """
    seen = {c for c in classes if c}
    if not seen:
        return _UNKNOWN
    if _SYNTHETIC in seen:
        return _SYNTHETIC
    if _UNKNOWN in seen:
        return _UNKNOWN
    if _DERIVED in seen:
        return _DERIVED
    return _REAL


def describe(source: str | None, *, historical_only: bool = False, as_of: str | None = None) -> dict[str, Any]:
    """A provenance block a tool can attach to its own answer."""
    klass = classify(source, historical_only=historical_only)
    out: dict[str, Any] = {
        "source": (source or "unknown"),
        "class": klass,
        "historical_only": bool(historical_only),
        "counts_as_live_price": klass == _REAL,
    }
    if as_of:
        out["as_of"] = as_of
    if klass == _SYNTHETIC:
        out["warning"] = "The data behind this answer is synthetic. It is not a market price."
    elif klass == _DERIVED and historical_only:
        out["warning"] = "The data behind this answer is historical, not a current price."
    return out


def from_bars(bars: Iterable[Mapping[str, Any]], as_of: str | None = None) -> dict[str, Any]:
    """Provenance for a set of bars, using the worst source present.

    Bars that declare nothing are ``unknown`` rather than assumed real — the
    endpoint always declares a source, so an undeclared bar is a defect worth
    seeing rather than a bar to trust.
    """
    sources: list[str] = []
    historical = False
    for bar in bars:
        sources.append(str(bar.get("source") or "unknown"))
        historical = historical or bool(bar.get("historical_only"))
    if not sources:
        return describe("unknown")
    worst = combine(classify(s, historical_only=False) for s in sources)
    distinct = sorted(set(sources))
    declared = distinct[0] if len(distinct) == 1 else "mixed"
    return {
        **describe(declared, historical_only=historical, as_of=as_of),
        "sources_present": distinct,
        "class": worst,
        "counts_as_live_price": worst == _REAL,
    }
