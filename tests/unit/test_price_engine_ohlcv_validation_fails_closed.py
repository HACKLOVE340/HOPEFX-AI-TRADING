# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Safety finding 2.5b — the validation wrapper must not fail open either.

`_validate_ohlcv_list` wrapped its whole body in `except Exception: return
bars`, commented "validation is non-fatal for live feed". It returns the
*input*, so whenever validation could not run at all the caller received
exactly the data that was never checked, indistinguishable from data that
passed.

This is the second half of finding 2.5. The first half — returning the
input when validation rejected every row — was the visible one. This one
is quieter and broader, because it does not need a single bad bar to
trigger. It needs only for validation to be unable to run:

* a missing dependency (`pandas`, or `aiohttp` via `data_layer.__init__`)
* an exception inside `validate_ohlcv` itself
* a bug in the DataFrame reconstruction

All three produce the same result: every bar the engine hands to a
strategy is unverified, and every metric downstream reports it as though
it had been checked. The first of those is not hypothetical — it is how
OHLCV validation was silently disabled for a period, with tests passing
throughout, because the tests were exercising nothing.

The comment was right about one thing: a validation crash should not take
the live feed down. It was wrong about the remedy. Not crashing is not
the same as passing the unchecked data along. The honest answer is to
return nothing and say so loudly — unmeasured data is absent, not
acceptable.
"""

from __future__ import annotations

import importlib

# The package attribute ``data_layer.orchestrator`` is the MarketDataOrchestrator
# instance, so a dotted monkeypatch string or ``import ... as`` would patch the
# wrong object. The module itself is what production code's ``from ... import``
# binds to, so the seam is the module object.
_ORCH = importlib.import_module("data_layer.orchestrator")
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pytest

from data.real_time_price_engine import RealTimePriceEngine

pytestmark = pytest.mark.unit

UTC = timezone.utc


@dataclass
class _Bar:
    """Same shape as `data.real_time_price_engine.OHLCV` for reconstruction."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


def _engine() -> RealTimePriceEngine:
    return RealTimePriceEngine({"symbols": ["XAUUSD"]})


def _valid_bars(count: int = 3) -> list[_Bar]:
    """Bars that should survive validation: ordered, in the past, sane prices."""
    start = datetime.now(UTC) - timedelta(hours=count + 1)
    return [
        _Bar(
            timestamp=start + timedelta(hours=i),
            open=2000.0 + i,
            high=2001.0 + i,
            low=1999.0 + i,
            close=2000.5 + i,
            volume=100.0,
        )
        for i in range(count)
    ]


def _break_validation(monkeypatch, exc: Exception):
    """Make `validate_ohlcv` raise, as a missing dependency or a bug would."""

    def _boom(*_args, **_kwargs):
        raise exc

    monkeypatch.setattr(_ORCH, "validate_ohlcv", _boom)


# ── the fail-open ───────────────────────────────────────────────────────────


def test_a_validator_that_raises_does_not_return_the_input(monkeypatch):
    _break_validation(monkeypatch, RuntimeError("unexpected shape"))
    eng = _engine()

    result = eng._validate_ohlcv_list(_valid_bars(), "XAUUSD")

    assert result == [], "bars that were never checked must not be handed on"


def test_a_missing_dependency_does_not_return_the_input(monkeypatch):
    """The case that actually happened: an import failure disabled validation."""
    _break_validation(monkeypatch, ImportError("No module named 'aiohttp'"))
    eng = _engine()

    result = eng._validate_ohlcv_list(_valid_bars(), "XAUUSD")

    assert result == [], "a missing import must not silently bypass validation"


def test_the_failure_is_counted_so_it_is_observable(monkeypatch):
    """A log line nobody reads is not observability. The count is checkable."""
    _break_validation(monkeypatch, RuntimeError("unexpected shape"))
    eng = _engine()

    assert eng._ohlcv_validation_failures == 0

    eng._validate_ohlcv_list(_valid_bars(), "XAUUSD")
    assert eng._ohlcv_validation_failures == 1

    eng._validate_ohlcv_list(_valid_bars(), "XAUUSD")
    assert eng._ohlcv_validation_failures == 2


def test_the_failure_is_logged_loudly(monkeypatch, caplog):
    _break_validation(monkeypatch, RuntimeError("unexpected shape"))
    eng = _engine()

    with caplog.at_level("ERROR", logger="data.real_time_price_engine"):
        eng._validate_ohlcv_list(_valid_bars(), "XAUUSD")

    assert any("unvalidated" in r.getMessage().lower() for r in caplog.records), (
        "the log has to say the data was not checked, not merely that something failed"
    )


# ── controls ───────────────────────────────────────────────────────────────


def test_valid_bars_still_pass_through_when_validation_works():
    """Control: the repair must not turn validation into a blanket refusal."""
    eng = _engine()
    bars = _valid_bars()

    result = eng._validate_ohlcv_list(bars, "XAUUSD")

    assert len(result) == len(bars)
    assert eng._ohlcv_validation_failures == 0


def test_an_empty_list_is_still_empty(monkeypatch):
    """Control: no bars in, no bars out, and nothing counted as a failure."""
    _break_validation(monkeypatch, RuntimeError("unexpected shape"))
    eng = _engine()

    assert eng._validate_ohlcv_list([], "XAUUSD") == []
    assert eng._ohlcv_validation_failures == 0


# ── Rule 1 ─────────────────────────────────────────────────────────────────


def test_the_refusal_comes_from_the_repair(monkeypatch):
    """Restore the old wrapper and the unchecked input comes straight back.

    This is the defect, restated as a test — and note it does not need a bad
    bar to trigger. Every bar here is valid; validation simply cannot run.
    """
    _break_validation(monkeypatch, RuntimeError("unexpected shape"))

    def _validate_with_the_defect(bars: list, symbol: str) -> list:
        """The pre-repair shape: `except Exception: return bars`."""
        if not bars:
            return bars
        try:
            return _ORCH.validate_ohlcv(bars, symbol=symbol)  # raises
        except Exception:
            return bars  # "validation is non-fatal for live feed"

    eng = _engine()
    bars = _valid_bars()

    leaked = _validate_with_the_defect(bars, "XAUUSD")
    assert leaked is bars, "the input is returned unchecked, same objects"

    repaired = eng._validate_ohlcv_list(bars, "XAUUSD")
    assert repaired == [], "and the repair returns nothing instead"
