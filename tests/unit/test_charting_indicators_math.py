"""Known-answer tests for charting/indicators.py.

charting/indicators.py feeds the chart engine and api/custom_indicators.py, and it
had about 31% line coverage. Every indicator here is pure arithmetic, so each test
checks a value worked out by hand from the formula in the module, not a value copied
from running the code. A wrong window, seed, or weight changes the answer and fails.
"""

from __future__ import annotations

import math

import pytest

from charting.indicators import (
    DEMA,
    EMA,
    OBV,
    RSI,
    SMA,
    TEMA,
    WMA,
    BollingerBands,
    IndicatorLibrary,
)


def test_sma_is_the_mean_of_each_window():
    assert SMA(period=3).calculate([1, 2, 3, 4, 5]) == pytest.approx([2.0, 3.0, 4.0])


def test_sma_returns_nothing_when_there_are_fewer_bars_than_the_period():
    assert SMA(period=3).calculate([1, 2]) == []


def test_wma_weights_the_newest_bar_most():
    # weights 1,2,3 over [1,2,3]: (1*1 + 2*2 + 3*3) / 6
    assert WMA(period=3).calculate([1, 2, 3]) == pytest.approx([14 / 6])


def test_ema_seeds_with_the_sma_then_smooths_with_k():
    # period 2 => k = 2/3, seed = mean(1,2) = 1.5
    # next: 3*(2/3) + 1.5*(1/3) = 2.5 ; next: 4*(2/3) + 2.5*(1/3) = 3.5
    assert EMA(period=2).calculate([1, 2, 3, 4]) == pytest.approx([1.5, 2.5, 3.5])


def test_ema_on_a_flat_series_stays_flat():
    assert EMA(period=3).calculate([7.0] * 10) == pytest.approx([7.0] * 8)


def test_dema_and_tema_of_a_flat_series_are_that_value_and_have_the_right_length():
    flat = [5.0] * 10
    dema = DEMA(period=3).calculate(flat)
    tema = TEMA(period=3).calculate(flat)
    # DEMA drops 2*(p-1) bars, TEMA drops 3*(p-1) bars, for p=3 and n=10.
    assert len(dema) == 10 - 2 * 2
    assert len(tema) == 10 - 3 * 2
    assert dema == pytest.approx([5.0] * len(dema))
    assert tema == pytest.approx([5.0] * len(tema))


def test_rsi_is_100_for_a_series_that_only_rises():
    rising = [float(i) for i in range(1, 21)]
    values = RSI(period=14).calculate(rising)
    assert values
    assert all(v == pytest.approx(100.0) for v in values)


def test_rsi_is_0_for_a_series_that_only_falls():
    falling = [float(100 - i) for i in range(20)]
    values = RSI(period=14).calculate(falling)
    assert values
    assert all(v == pytest.approx(0.0) for v in values)


def test_rsi_has_one_value_per_bar_after_the_warm_up():
    n, period = 20, 14
    values = RSI(period=period).calculate([float(i % 3) for i in range(n)])
    assert len(values) == (n - 1) - period


def test_rsi_needs_more_bars_than_its_period():
    assert RSI(period=14).calculate([1.0] * 14) == []


def test_bollinger_bands_collapse_onto_the_mean_for_a_flat_series():
    upper, mid, lower = BollingerBands(period=3).calculate_full([4.0] * 5)
    assert mid == pytest.approx([4.0] * 3)
    assert upper == pytest.approx([4.0] * 3)
    assert lower == pytest.approx([4.0] * 3)


def test_bollinger_bands_are_mean_plus_and_minus_two_population_std_devs():
    window = [1.0, 2.0, 3.0]
    upper, mid, lower = BollingerBands(period=3, std_dev=2.0).calculate_full(window)
    mean = 2.0
    std = math.sqrt(((1 - mean) ** 2 + (2 - mean) ** 2 + (3 - mean) ** 2) / 3)
    assert mid == pytest.approx([mean])
    assert upper == pytest.approx([mean + 2 * std])
    assert lower == pytest.approx([mean - 2 * std])


def test_obv_adds_volume_on_up_closes_subtracts_on_down_and_holds_on_flat():
    close = [10.0, 11.0, 10.0, 10.0]
    volume = [5.0, 6.0, 7.0, 8.0]
    # start 5; up +6 -> 11; down -7 -> 4; flat -> 4
    assert OBV().calculate_cv(close, volume) == pytest.approx([5.0, 11.0, 4.0, 4.0])


def test_obv_without_volume_counts_each_bar_as_one():
    assert OBV().calculate([1.0, 2.0, 1.0]) == pytest.approx([1.0, 2.0, 1.0])


def test_obv_of_no_closes_is_empty():
    assert OBV().calculate_cv([], []) == []


def test_indicator_library_registers_the_names_the_chart_asks_for():
    lib = IndicatorLibrary()
    for name in ("SMA", "EMA", "RSI", "STOCH", "STOCHASTIC", "WILLIAMSR", "WILLIAMS_R"):
        assert name in lib.indicators, name
