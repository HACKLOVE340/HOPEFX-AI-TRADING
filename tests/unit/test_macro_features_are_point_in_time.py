"""Macro data reaches a bar only once it was public, and missing stays missing.

Regression tests for the two macro leaks recorded in MASTER_OUTSTANDING §A31
item 23:

* every macro join used ``reindex(method="ffill")`` on the observation date, so
  a daily close dated D was used by bars stamped from D 00:00, a monthly series
  dated on the first of its reference month weeks before its release, and a
  quarterly WGC series months before its report;
* every join then ran ``fillna(0.0)``, so bars before a series started (or in a
  gap) received zero readings.

Each test below failed on the tree before ``ml/macro_alignment.py`` existed.
They need only numpy and pandas.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml import macro_features as mf
from ml.advanced_features import add_cot_proxy_features, add_intermarket_features
from ml.macro_store import MacroStore

UTC = "UTC"


def _daily_bars(start: str = "2024-01-01", end: str = "2024-06-28") -> pd.DataFrame:
    idx = pd.bdate_range(start, end, tz=UTC)
    rng = np.random.default_rng(7)
    close = 2000 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx))))
    return pd.DataFrame(
        {
            "open": close * (1 - 0.001),
            "high": close * 1.004,
            "low": close * 0.996,
            "close": close,
            "volume": rng.integers(1_000, 5_000, len(idx)).astype(float),
        },
        index=idx,
    )


def _macro_daily(index: pd.DatetimeIndex, names: tuple[str, ...]) -> pd.DataFrame:
    rng = np.random.default_rng(11)
    data = {}
    for k, name in enumerate(names):
        base = {"vix": 18.0, "yield_10y": 4.0, "yield_5y": 3.8}.get(name, 100.0 + 10 * k)
        data[name] = base * np.exp(np.cumsum(rng.normal(0, 0.01, len(index))))
    return pd.DataFrame(data, index=index.tz_localize(None))


_ALL_DAILY = (
    "dxy",
    "vix",
    "yield_10y",
    "yield_5y",
    "gold_etf",
    "gold",
    "silver",
    "spx",
    "tips",
    "copper",
    "oil",
    "usdcny",
)


# ── same-day join ─────────────────────────────────────────────────────────────


def test_a_daily_close_is_not_used_on_its_own_date() -> None:
    bars = _daily_bars()
    macro = pd.DataFrame({"dxy": 100.0}, index=bars.index.tz_localize(None))
    jump = pd.Timestamp("2024-03-15")
    macro.loc[macro.index >= jump, "dxy"] = 110.0

    out = mf.add_macro_features(bars, macro_df=macro)
    ret = out["macro_dxy_ret"]

    assert ret.loc[pd.Timestamp("2024-03-15", tz=UTC)] == pytest.approx(0.0), (
        "the 2024-03-15 close was used by the bar stamped 2024-03-15"
    )
    assert ret.loc[pd.Timestamp("2024-03-18", tz=UTC)] == pytest.approx(0.1)


def test_changing_the_newest_macro_close_does_not_change_that_days_features() -> None:
    bars = _daily_bars()
    macro = _macro_daily(bars.index, _ALL_DAILY)
    base = mf.add_macro_features(bars, macro_df=macro)

    bumped = macro.copy()
    bumped.iloc[-1] = bumped.iloc[-1] * 1.5
    moved = mf.add_macro_features(bars, macro_df=bumped)

    last = bars.index[-1]
    changed = [c for c in mf.MACRO_COLUMNS if not np.isclose(base.at[last, c], moved.at[last, c], equal_nan=True)]
    assert changed == [], f"features on {last.date()} read that day's macro close: {changed}"


@pytest.mark.parametrize("builder", [add_intermarket_features, add_cot_proxy_features])
def test_intermarket_and_cot_proxies_do_not_read_the_same_days_close(builder) -> None:
    bars = _daily_bars()
    macro = _macro_daily(bars.index, ("dxy", "vix", "yield_10y", "gold_etf", "spx", "oil"))
    base = builder(bars, macro_df=macro)

    bumped = macro.copy()
    bumped.iloc[-1] = bumped.iloc[-1] * 1.5
    moved = builder(bars, macro_df=bumped)

    last = bars.index[-1]
    cols = [c for c in base.columns if c.startswith(("im_", "cot_")) and c not in bars.columns]
    assert cols, "the builder produced no macro-derived column to check"
    changed = [c for c in cols if not np.isclose(base.at[last, c], moved.at[last, c], equal_nan=True)]
    assert changed == [], f"{builder.__name__} read that day's macro close in {changed}"


def test_hourly_bars_do_not_see_a_close_printed_later_that_day() -> None:
    store = MacroStore()
    for day, value in [("2026-08-05", 14.0), ("2026-08-06", 15.0), ("2026-08-07", 16.0), ("2026-08-10", 30.0)]:
        store.update("vix", day, value)
    hours = pd.date_range("2026-08-10 00:00", "2026-08-10 23:00", freq="1h", tz=UTC)
    aligned = store.align_to_hourly(pd.DataFrame({"close": 1.0}, index=hours))

    assert not (aligned["vix"] == 30.0).any(), "Monday's VIX close was used by Monday's hourly bars"
    assert aligned["vix"].notna().all()


# ── release delays of slow series ─────────────────────────────────────────────


def test_monthly_cpi_is_not_used_before_its_release() -> None:
    store = MacroStore()
    store.update("cpi", "2024-01-01", 300.0)  # January CPI, released mid-February
    store.update("cpi", "2024-02-01", 301.0)  # February CPI, released mid-March
    hours = pd.date_range("2024-02-01", "2024-02-29 23:00", freq="1h", tz=UTC)
    aligned = store.align_to_hourly(pd.DataFrame({"close": 1.0}, index=hours))["cpi"]

    assert not (aligned == 301.0).any(), "February CPI was used during February"
    assert aligned.loc[: pd.Timestamp("2024-02-20 23:00", tz=UTC)].isna().all(), (
        "January CPI was used before its mid-February release"
    )
    assert (aligned.loc[pd.Timestamp("2024-02-21", tz=UTC) :] == 300.0).all()


def test_quarterly_wgc_demand_is_not_used_before_its_report() -> None:
    bars = _daily_bars("2024-01-01", "2024-06-28")
    macro = pd.DataFrame(
        {"wgc_central_bank": [100.0, 200.0]},
        index=pd.DatetimeIndex(["2024-01-01", "2024-04-01"]),  # Q1, Q2 as the WGC parser stamps them
    )
    out = mf.add_macro_features(bars, macro_df=macro)["macro_wgc_central_bank_chg"]

    assert out.loc[pd.Timestamp("2024-04-01", tz=UTC)] != pytest.approx(100.0), (
        "the Q2 figure was used on the first day of Q2"
    )
    assert out.loc[: pd.Timestamp("2024-05-15", tz=UTC)].isna().all()


# ── missing stays missing ─────────────────────────────────────────────────────


def test_bars_before_a_series_starts_are_missing_not_zero() -> None:
    bars = _daily_bars()
    first = pd.Timestamp("2024-03-01")
    macro = _macro_daily(bars.index, ("vix", "dxy"))
    macro.loc[macro.index < first, "vix"] = np.nan

    out = mf.add_macro_features(bars, macro_df=macro)
    before = out.loc[: pd.Timestamp("2024-03-01", tz=UTC)]

    for col in ("macro_vix_level", "macro_vix_spike", "macro_vix_z20", "macro_risk_off_score"):
        assert before[col].isna().all(), f"{col} reported a value before VIX existed: {before[col].dropna().head(3)}"
    assert out.loc[pd.Timestamp("2024-03-04", tz=UTC), "macro_vix_level"] == pytest.approx(macro.loc[first, "vix"])


@pytest.mark.parametrize("builder", [add_intermarket_features, add_cot_proxy_features])
def test_intermarket_and_cot_proxies_are_missing_before_their_series_start(builder) -> None:
    bars = _daily_bars()
    macro = _macro_daily(bars.index, ("dxy", "vix", "yield_10y", "gold_etf", "spx", "oil"))
    macro.loc[macro.index < pd.Timestamp("2024-03-01")] = np.nan

    out = builder(bars, macro_df=macro)
    early = out.loc[: pd.Timestamp("2024-02-28", tz=UTC)]
    cols = [c for c in out.columns if c.startswith(("im_", "cot_large", "cot_cb", "cot_geo"))]
    assert cols
    filled = [c for c in cols if early[c].notna().any()]
    assert filled == [], f"{builder.__name__} filled {filled} before any macro data existed"


def test_fetched_history_keeps_pre_history_missing(monkeypatch) -> None:
    from datetime import datetime, timezone

    class _FakeYF:
        @staticmethod
        def download(ticker, start, end, **_kw):
            idx = pd.bdate_range("2024-01-01", "2024-02-29")
            if ticker == "^VIX":
                idx = idx[idx >= "2024-02-01"]  # starts later than the others
            return pd.DataFrame({"Close": np.linspace(10.0, 20.0, len(idx))}, index=idx)

    real_import = mf.importlib.import_module
    monkeypatch.setattr(
        mf.importlib, "import_module", lambda name: _FakeYF if name == "yfinance" else real_import(name)
    )
    df = mf.fetch_macro_history(datetime(2024, 1, 1, tzinfo=timezone.utc), datetime(2024, 2, 29, tzinfo=timezone.utc))

    assert df.loc[: pd.Timestamp("2024-01-31"), "vix"].isna().all(), "VIX before its first print became 0.0"


def test_a_store_series_without_a_publication_rule_is_not_used() -> None:
    store = MacroStore()
    store.update("mystery_index", "2026-08-06", 5.0)
    hours = pd.date_range("2026-08-10", periods=6, freq="1h", tz=UTC)
    aligned = store.align_to_hourly(pd.DataFrame({"close": 1.0}, index=hours), series=["mystery_index"])
    assert aligned["mystery_index"].isna().all()


def test_store_output_is_not_delayed_a_second_time() -> None:
    store = MacroStore()
    for day in pd.bdate_range("2026-07-01", "2026-08-07"):
        store.update("vix", day, 10.0 + day.day)
    hours = pd.date_range("2026-08-03", "2026-08-07 23:00", freq="1h", tz=UTC)
    bars = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 0.0}, index=hours)
    aligned = store.align_to_hourly(bars)

    out = mf.add_macro_features(bars, macro_df=aligned)
    pd.testing.assert_series_equal(out["macro_vix_level"], aligned["vix"].rename("macro_vix_level"), check_freq=False)
    assert out["macro_vix_level"].notna().any(), "two all-missing series would compare equal and prove nothing"


def test_the_training_matrix_drops_bars_that_had_no_macro_instead_of_learning_zeros() -> None:
    from ml.advanced_features import build_advanced_features

    bars = _daily_bars("2023-01-02", "2024-06-28")
    macro = _macro_daily(bars.index, ("dxy", "vix", "yield_10y", "yield_5y", "gold_etf", "spx", "oil"))
    start = pd.Timestamp("2023-09-01")
    macro = macro.loc[macro.index >= start]

    X, y = build_advanced_features(bars, macro_df=macro, horizon=1, use_filtered_target=False, smoke=True)

    assert len(X) > 0 and X.index.equals(y.index)
    assert X.index.min() > pd.Timestamp(start, tz=UTC), (
        f"rows from {X.index.min().date()} were trained on before any macro value was public"
    )
    macro_cols = [c for c in X.columns if c.startswith(("macro_", "im_"))]
    assert macro_cols and not X[macro_cols].isna().any().any()
