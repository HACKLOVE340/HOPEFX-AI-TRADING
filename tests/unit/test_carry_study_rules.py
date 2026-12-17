"""Rules of the pre-registered currency-carry trial (scripts/research/carry_2026_12_16).

Synthetic data only: nothing here reads rate data or writes the Gate M ledger.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("carry_trial", ROOT / "scripts/research/carry_2026_12_16/run_trial.py")
carry = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(carry)

NON_USD = [c for c in carry.CCYS if c != "USD"]


def _spot(start="2010-01-01", end="2010-12-31", drift=None) -> pd.DataFrame:
    idx = pd.bdate_range(start, end)
    data = {c: np.ones(len(idx)) for c in NON_USD}
    if drift:
        for c, g in drift.items():
            data[c] = np.cumprod(np.full(len(idx), 1.0 + g))
    return pd.DataFrame(data, index=idx)


def _rates(months, values: dict[str, float]) -> pd.DataFrame:
    idx = pd.period_range(months[0], months[1], freq="M")
    return pd.DataFrame({c: np.full(len(idx), values[c]) for c in carry.CCYS}, index=idx)


RATES = {"AUD": 5.0, "NZD": 4.0, "GBP": 3.0, "CAD": 2.5, "USD": 2.0, "EUR": 1.0, "CHF": 0.5, "JPY": 0.1}


def test_target_weights_long_top_three_short_bottom_three():
    w = carry.target_weights(pd.Series(RATES))
    assert w == pytest.approx({"AUD": 1 / 3, "NZD": 1 / 3, "GBP": 1 / 3, "EUR": -1 / 3, "CHF": -1 / 3, "JPY": -1 / 3})
    assert sum(w.values()) == pytest.approx(0.0)


def test_target_weights_ties_break_by_code_and_need_six_ranked():
    tie = pd.Series(dict.fromkeys(carry.CCYS, 1.0))
    w = carry.target_weights(tie)
    assert [c for c, v in w.items() if v > 0] == ["AUD", "CAD", "CHF"]
    assert [c for c, v in w.items() if v < 0] == ["JPY", "NZD", "USD"]
    five = pd.Series(RATES).iloc[:5].reindex(list(carry.CCYS))
    assert carry.target_weights(five) == {}


def test_flat_spot_earns_the_rate_differential_less_fee_and_cost():
    S, R = _spot(), _rates(("2009-11", "2010-12"), RATES)
    out = carry.run_book(S, R)
    r = out["returns"]
    # long AUD, NZD, GBP; short EUR, CHF, JPY: differential vs USD
    diff = (3.0 + 2.0 + 1.0) / 3 - (-1.0 - 1.5 - 1.9) / 3  # percent per year
    days = pd.Series(r.index).diff().dt.days.to_numpy()[1:]
    expected = (diff - 100 * carry.ADMIN_FEE * 2.0) * days / 36500.0
    assert r.iloc[1:].to_numpy() == pytest.approx(expected, rel=1e-9)
    assert out["mean_gross"] == pytest.approx(2.0)
    assert out["trades"] == 6  # the entry only; the ranking never changes


def test_signal_uses_last_months_rate_not_this_months():
    S = _spot("2010-01-01", "2010-06-30")
    R = _rates(("2009-12", "2010-06"), RATES)
    R.loc[pd.Period("2010-03", "M"), "JPY"] = 9.0  # JPY becomes the top rate in March only
    months = {m["month"]: m["weights"] for m in carry.run_book(S, R)["months"]}
    assert months["2010-03"].get("JPY", 0) < 0  # decided at end of March with February's rate
    assert months["2010-04"].get("JPY", 0) > 0  # decided at end of April with March's rate
    assert months["2010-05"].get("JPY", 0) < 0


def test_no_book_is_held_past_june_2024_or_into_the_sealed_window():
    S, R = _spot("2024-01-01", "2024-07-09"), _rates(("2023-11", "2024-07"), RATES)
    out = carry.run_book(S, R)
    assert out["returns"].index.max() <= pd.Timestamp("2024-06-28")
    assert all(m["month"] < "2024-06" for m in out["months"])


def test_spot_moves_enter_with_the_weight_sign():
    S = _spot(drift={"AUD": 0.001})  # AUD rises against USD every day
    R = _rates(("2009-11", "2010-12"), dict.fromkeys(carry.CCYS, 1.0))  # no differential
    R["AUD"] = 5.0  # but AUD has the top rate, so it is held long
    R["USD"] = 1.0
    out = carry.run_book(S, R, admin_fee=0.0)
    r = out["returns"].iloc[1:]
    carry_part = 4.0 / 3 * pd.Series(r.index).diff().dt.days.to_numpy()[1:] / 36500.0
    assert (r.iloc[1:].to_numpy() - carry_part > 0).all()


def test_missing_rate_files_refuse_to_run(tmp_path):
    with pytest.raises(carry.MissingInput):
        carry.load(tmp_path)


def test_a_rate_gap_longer_than_three_months_stops_the_run():
    S = _spot("2010-01-01", "2010-12-31")
    R = _rates(("2009-11", "2010-12"), RATES)
    R.loc[pd.Period("2010-04", "M") : pd.Period("2010-08", "M"), "GBP"] = np.nan
    with pytest.raises(carry.MissingInput):
        carry.run_book(S, R)
