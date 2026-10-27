# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Edge paths in risk/manager.py that the sizing and limit suites did not reach.

Covers the order-quantity ceiling override and its fallbacks, the rolling
correlation between symbols (live value, flat-series guard, short history,
bad data falling back to the static table), the correlation proxy, and the
risk-at-stop cap in ``size_order``. The cap binds only when a stop lies further
from entry than the entry price itself (the position and loss ceilings share one
percentage), so the test uses such a stop; a tight stop must leave the order
unchanged.
"""

from __future__ import annotations

import sys
from unittest.mock import MagicMock

import pytest

import risk.manager as rm_mod
from risk.manager import RiskManager, _CorrelationDict, _executable_lot_ceiling, _RollingCorrelation

pytestmark = pytest.mark.unit


# ── order quantity ceiling ───────────────────────────────────────────────────


def test_the_ceiling_comes_from_the_environment_when_set(monkeypatch):
    monkeypatch.setenv("ORDER_MAX_QTY", "25")
    assert _executable_lot_ceiling() == 25.0


def test_a_non_numeric_override_is_logged_and_the_validator_default_is_used(monkeypatch, caplog):
    monkeypatch.setenv("ORDER_MAX_QTY", "lots")
    value = _executable_lot_ceiling()
    assert isinstance(value, float)
    assert value > 0
    assert "is not a number" in caplog.text


def test_the_ceiling_fails_open_to_the_known_default_when_validation_is_unavailable(monkeypatch):
    monkeypatch.delenv("ORDER_MAX_QTY", raising=False)
    monkeypatch.setitem(sys.modules, "validation", None)  # import raises ImportError
    assert _executable_lot_ceiling() == 10.0


# ── rolling correlation ──────────────────────────────────────────────────────


def _feed(corr: _RollingCorrelation, s1: str, prices1, s2: str, prices2) -> None:
    for a, b in zip(prices1, prices2, strict=True):
        corr.update(s1, a)
        corr.update(s2, b)


def test_identical_moves_read_as_full_correlation():
    corr = _RollingCorrelation(window=100, min_bars=10)
    base = [100.0 * (1.01**i) for i in range(40)]
    _feed(corr, "EURUSD", base, "GBPUSD", base)
    assert corr.get("EURUSD", "GBPUSD") == pytest.approx(1.0, abs=1e-9)


def test_a_flat_series_has_no_correlation_rather_than_a_division_by_zero():
    corr = _RollingCorrelation(window=100, min_bars=10)
    _feed(corr, "EURUSD", [1.10] * 40, "GBPUSD", [1.30 + 0.01 * (i % 3) for i in range(40)])
    assert corr.get("EURUSD", "GBPUSD") == 0.0


def test_short_history_falls_back_to_the_static_table():
    corr = _RollingCorrelation(window=100, min_bars=30)
    _feed(corr, "EURUSD", [1.1, 1.2, 1.3], "GBPUSD", [1.3, 1.31, 1.29])
    static = _RollingCorrelation._STATIC.get(("EURUSD", "GBPUSD"), 0.0)
    assert corr.get("EURUSD", "GBPUSD") == static


def test_an_unseen_pair_falls_back_to_zero_when_it_is_not_in_the_static_table():
    corr = _RollingCorrelation(window=100, min_bars=5)
    assert corr.get("ABC", "XYZ") == 0.0


def test_bad_price_data_falls_back_to_the_static_table_and_logs(caplog):
    corr = _RollingCorrelation(window=100, min_bars=3)
    for i in range(6):
        corr.update("EURUSD", 1.1 + i * 0.01)
        corr.update("GBPUSD", "not-a-price" if i == 4 else 1.3 + i * 0.01)  # stored, but not a number
    with caplog.at_level("DEBUG"):
        value = corr.get("EURUSD", "GBPUSD")
    static = _RollingCorrelation._STATIC.get(("EURUSD", "GBPUSD"), 0.0)
    assert value == static
    assert "Live correlation computation failed" in caplog.text


def test_the_window_is_bounded_per_symbol():
    corr = _RollingCorrelation(window=5, min_bars=3)
    for i in range(20):
        corr.update("EURUSD", 1.0 + i * 0.001)
    assert len(corr._prices["EURUSD"]) == 5


def test_the_correlation_proxy_reads_a_tuple_key_and_refuses_anything_else():
    proxy = _CorrelationDict()
    assert proxy.get(("EURUSD", "GBPUSD")) == rm_mod._rolling_corr.get("EURUSD", "GBPUSD")
    assert proxy.get("EURUSD", 0.42) == 0.42  # not a pair key: the default
    assert proxy.get(("EURUSD",), 0.42) == 0.42  # wrong length: the default


# ── risk-at-stop cap in size_order ───────────────────────────────────────────


def _signal(stop_loss_price=None, direction="long"):
    s = MagicMock()
    s.confidence = 0.75
    s.probability = 0.55
    s.direction = direction
    s.symbol = "XAU_USD"
    s.tick_mid = 1950.0
    s.tick_spread = 1.0
    s.data_quality = 1.0
    s.features = {}
    s.stop_loss_price = stop_loss_price
    return s


def test_a_stop_further_than_the_entry_price_shrinks_the_order():
    # The position cap and the loss-at-stop cap share one percentage, and the
    # notional is already within it. Loss at the stop is then notional *
    # distance / entry, which exceeds the cap only when the stop is further
    # from entry than entry itself. A short with its stop 2050 above a 1950
    # entry is such a case: the loss-at-stop cap must bind.
    rm = RiskManager()
    no_stop = rm.size_order(_signal(None, direction="short")).quantity
    beyond = rm.size_order(_signal(4000.0, direction="short")).quantity
    assert no_stop > 0
    assert 0 < beyond < no_stop


def test_a_tight_stop_leaves_the_order_unchanged():
    rm = RiskManager()
    no_stop = rm.size_order(_signal(None)).quantity
    tight_stop = rm.size_order(_signal(1949.0)).quantity  # 1 point away: the cap does not bind
    assert tight_stop == pytest.approx(no_stop)
