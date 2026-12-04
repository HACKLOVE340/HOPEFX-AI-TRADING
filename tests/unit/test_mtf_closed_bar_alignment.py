"""Closed-bar alignment of higher timeframes, proven by changing the future.

Two layers are checked against one rule — a value attached to a decision at
time T may depend only on bars that have CLOSED at or before T:

* the existing daily -> W/M/Q path in ``ml/mtf_features.py``
  (``_resample_ohlcv`` + ``_align_to_daily``), audited here, unchanged;
* ``resample_closed_bars`` + ``align_closed_bars`` (H1 -> H4/D1/W1/MN1), which
  takes H1 bars stamped at bar OPEN (as ``ml.benchmark.data.load_h1`` returns
  them: the D1 bar stamped 00:00 UTC opens that day) and closes a bar by its
  wall-clock end, never by the last H1 bar that happens to be present.

Each check changes or removes only what lies after the decision and rebuilds
from the raw bars; a deliberately leaky alignment must fail the same check, so
a green run means something.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml import mtf_features as mtf

# ── helpers ──────────────────────────────────────────────────────────────────


def _h1(n_days: int = 120, seed: int = 3) -> pd.DataFrame:
    """Every calendar hour (crypto-like), stamped at bar open, UTC."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2021-01-04", periods=24 * n_days, freq="h", tz="UTC")
    close = 100 * np.exp(np.cumsum(0.002 * rng.standard_normal(len(idx))))
    open_ = np.r_[100.0, close[:-1]]
    wick = np.abs(rng.standard_normal(len(idx))) * 0.001 * close
    return pd.DataFrame(
        {
            "open": open_,
            "high": np.maximum(open_, close) + wick,
            "low": np.minimum(open_, close) - wick,
            "close": close,
        },
        index=idx,
    )


def _decisions(h1: pd.DataFrame) -> pd.DatetimeIndex:
    """Each H1 row is decided at its bar's close (open stamp + 1 hour)."""
    return h1.index + pd.Timedelta(hours=1)


def _aligned(h1: pd.DataFrame, tf: str, decisions: pd.DatetimeIndex) -> pd.DataFrame:
    return mtf.align_closed_bars(mtf.resample_closed_bars(h1, tf), decisions)


def _same_up_to(a: pd.DataFrame, b: pd.DataFrame, t) -> bool:
    a, b = a.loc[a.index <= t], b.reindex(a.index[a.index <= t])
    eq = (a == b) | (a.isna() & b.isna())
    return bool(eq.all().all())


TFS = ["4h", "1D", "1W", "1M"]

# ── H1 -> HTF: the new closed-bar path ───────────────────────────────────────


@pytest.mark.parametrize("tf", TFS)
@pytest.mark.parametrize("t_hours", [24 * 40 + 6, 24 * 61 + 23, 24 * 90 + 13])
def test_htf_values_ignore_every_change_after_the_decision(tf, t_hours) -> None:
    h1 = _h1()
    dec = _decisions(h1)
    t = dec[t_hours]
    base = _aligned(h1, tf, dec)
    assert base.loc[t, ["open", "high", "low", "close"]].notna().all(), "vacuous: nothing attached at t"
    after = h1.index >= t  # bars opening at/after the decision are the future
    scaled = h1.copy()
    scaled.loc[after] *= 3.0
    truncated = h1.loc[~after]
    for name, frame in {"scale": scaled, "truncate": truncated}.items():
        moved = _aligned(frame, tf, dec)
        assert _same_up_to(base, moved, t), f"{tf}: future H1 bars changed the value attached at or before {t} ({name})"


@pytest.mark.parametrize("tf", TFS)
def test_a_forming_bar_is_never_attached(tf) -> None:
    h1 = _h1()
    dec = _decisions(h1)
    a = _aligned(h1, tf, dec)
    ok = a["closes_at"].notna()
    assert ok.any()
    assert (a.loc[ok, "closes_at"] <= a.index[ok]).all()
    # the bar attached is the LATEST closed one: the next bar has not closed yet
    htf = mtf.resample_closed_bars(h1, tf)
    nxt = htf["closes_at"].searchsorted(a.loc[ok, "closes_at"], side="right")
    later = htf["closes_at"].to_numpy()[np.minimum(nxt, len(htf) - 1)]
    has_next = nxt < len(htf)
    assert (later[has_next] > a.index[ok][has_next]).all()


def test_a_truncated_trailing_bar_is_not_attached_after_its_data_ends() -> None:
    h1 = _h1()
    cut = pd.Timestamp("2021-02-17 10:00", tz="UTC")  # inside the 08:00-12:00 H4 bar
    part = h1.loc[h1.index < cut]
    htf = mtf.resample_closed_bars(part, "4h")
    last = htf.iloc[-1]
    assert last["closes_at"] == pd.Timestamp("2021-02-17 12:00", tz="UTC")
    assert last["n_bars"] == 2  # 08:00 and 09:00 only; the bar is short, and it is labelled so
    a = mtf.align_closed_bars(htf, pd.DatetimeIndex([cut]))
    assert a.loc[cut, "closes_at"] == pd.Timestamp("2021-02-17 08:00", tz="UTC")


def test_the_checker_catches_a_leaky_alignment() -> None:
    """Attaching the bar that CONTAINS the decision (open-stamp asof) must fail the check."""
    h1 = _h1()
    dec = _decisions(h1)
    t = dec[24 * 40 + 6]

    def leaky(frame):
        htf = mtf.resample_closed_bars(frame, "1D").reset_index()
        d = pd.DataFrame({"t": dec})
        return pd.merge_asof(d, htf, left_on="t", right_on="opens_at").set_index("t")

    scaled = h1.copy()
    scaled.loc[h1.index >= t] *= 3.0
    assert not _same_up_to(leaky(h1), leaky(scaled), t)


def test_sub_h1_timeframes_are_refused() -> None:
    for tf in ("1min", "5min", "15min", "30min"):
        with pytest.raises(ValueError, match="minute"):
            mtf.resample_closed_bars(_h1(5), tf)


def test_bars_are_built_from_bar_open_stamps() -> None:
    h1 = _h1(10)
    d1 = mtf.resample_closed_bars(h1, "1D")
    first = d1.iloc[0]
    day = h1.loc[h1.index < h1.index[0] + pd.Timedelta(days=1)]
    assert first["open"] == day["open"].iloc[0] and first["close"] == day["close"].iloc[-1]
    assert first["n_bars"] == 24
    assert d1.index[0] == pd.Timestamp("2021-01-04", tz="UTC")
    assert first["closes_at"] == pd.Timestamp("2021-01-05", tz="UTC")
    w1 = mtf.resample_closed_bars(h1, "1W")
    assert w1.index[0].dayofweek == 0  # weeks open Monday 00:00 UTC


# ── daily -> W/M/Q: the existing path, audited ──────────────────────────────


def _daily(n: int = 400, seed: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2021-01-04", periods=n)
    close = 100 * np.exp(np.cumsum(0.01 * rng.standard_normal(n)))
    open_ = np.r_[100.0, close[:-1]]
    return pd.DataFrame(
        {
            "Date": dates,
            "open": open_,
            "high": np.maximum(open_, close) * 1.002,
            "low": np.minimum(open_, close) * 0.998,
            "close": close,
            "volume": 1.0,
        }
    )


def _existing(df: pd.DataFrame, rule: str, dates: pd.DatetimeIndex) -> pd.DataFrame:
    return mtf._align_to_daily(mtf._resample_ohlcv(df, rule), dates)


@pytest.mark.parametrize("rule", ["W-FRI", "ME", "QE"])
@pytest.mark.parametrize("t_pos", [150, 233, 301])
def test_existing_daily_alignment_ignores_the_future(rule, t_pos) -> None:
    df = _daily()
    dates = pd.DatetimeIndex(df["Date"])
    t = dates[t_pos]
    base = _existing(df, rule, dates)
    assert base.loc[t].notna().all()
    scaled = df.copy()
    scaled.loc[scaled["Date"] > t, ["open", "high", "low", "close"]] *= 3.0
    trunc = df.loc[df["Date"] <= t]
    for name, f in {"scale": scaled, "truncate": trunc}.items():
        moved = _existing(f, rule, dates)
        assert _same_up_to(base, moved, t), f"{rule}: {name} after {t.date()} moved a value at or before it"


def test_existing_path_fails_the_check_with_a_left_labelled_period() -> None:
    """Planted leak: periods stamped at their START and forward-filled unshifted."""
    df = _daily()
    dates = pd.DatetimeIndex(df["Date"])
    t = next(d for d in dates[230:] if d.dayofweek == 1)  # a Tuesday: its period runs on to Thursday

    def leaky(f):
        x = f.set_index(pd.to_datetime(f["Date"]))[["open", "high", "low", "close"]]
        w = x.resample("W-FRI", label="left", closed="left").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last"}
        )
        return w.reindex(dates, method="ffill")

    scaled = df.copy()
    scaled.loc[scaled["Date"] > t, ["open", "high", "low", "close"]] *= 3.0
    assert not _same_up_to(leaky(df), leaky(scaled), t)


def test_existing_path_lag_is_conservative_as_the_contract_says() -> None:
    """The contract records a median weekly lag of ~10 days and monthly ~45: still true."""
    df = _daily()
    dates = pd.DatetimeIndex(df["Date"])
    lags = {}
    for rule in ("W-FRI", "ME"):
        htf = mtf._resample_ohlcv(df, rule)
        label = pd.Series(htf.index, index=htf.index).shift(1).reindex(dates, method="ffill")
        lags[rule] = float((dates - pd.DatetimeIndex(label)).days.to_series().median())
    assert 9 <= lags["W-FRI"] <= 11
    assert 40 <= lags["ME"] <= 50
