"""Every column the benchmark feeds a model at row t is fixed by bars up to t.

``ml/benchmark/data.py::symbol_table`` builds features and labels side by side,
and three of its lines read the future on purpose (``_fwd_mean``, the reversed
``minlow`` rolling, ``c.shift(-h)``) — the labels. ``security/code_analyzer``
flags them as look-ahead; whether that is a leak depends only on whether a
forward-looking column reaches a model input. This file answers that by
behaviour, not by name:

* the future after day t is changed at the H1 level and the table rebuilt
  THROUGH ``daily_from_h1``, so a leak through which days survive the session
  filter is visible (``test_ml_benchmark_harness.py::test_features_do_not_look_ahead``
  scales the daily frame and keeps its index, so it cannot see one);
* the feature lists are built the way ``ml/benchmark/harness.py`` builds them
  (``run_vol`` adds every ``ndow_*`` to ``VOL_X`` and ``HAR_X``; ``run_bucket``
  uses ``regime_features`` / ``adverse_features``; ``run_direction`` uses
  every ``dir_*``);
* a planted leak must make the checker fail, so a green run means something.

``ndow_*`` is NOT causal: it is the weekday of the next row that survived the
session filter, and whether day t+1 survives depends on day t+1's bars. That is
pinned below as a strict xfail; it is reported, not fixed here, because fixing
it changes the inputs of committed benchmark evidence.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml.benchmark import data as bdata

HORIZONS = (1, 5)
N_DAYS = 460  # > TRAIL (252) + 22 + h, so every trailing feature is populated at t
T_POS = 400  # row whose features are checked


def _h1(symbol: str, seed: int) -> bdata.H1Bars:
    """Synthetic 24-bar days: weekdays for FX, every calendar day for crypto."""
    rng = np.random.default_rng(seed)
    crypto = symbol in bdata.CRYPTO
    days = (
        pd.date_range("2021-01-04", periods=N_DAYS, freq="D", tz="UTC")
        if crypto
        else pd.bdate_range("2021-01-04", periods=N_DAYS, tz="UTC")
    )
    vol = np.exp(np.log(0.01) + 0.3 * rng.standard_normal(len(days)))
    stamps = (days.values[:, None] + (np.arange(24) * 3600 * 10**9).astype("timedelta64[ns]")).ravel()
    step = (np.repeat(vol, 24) / np.sqrt(24)) * rng.standard_normal(len(stamps))
    close = 100.0 * np.exp(np.cumsum(step))
    open_ = np.r_[100.0, close[:-1]]
    wick = np.abs(rng.standard_normal(len(stamps))) * 0.001 * close
    frame = pd.DataFrame(
        {
            "open": open_,
            "high": np.maximum(open_, close) + wick,
            "low": np.minimum(open_, close) - wick,
            "close": close,
        },
        index=pd.DatetimeIndex(stamps, tz="UTC"),
    )
    return bdata.H1Bars(symbol, frame, "<synthetic>", len(frame), 0, 0, "synthetic")


def _table(bars: bdata.H1Bars, frame: pd.DataFrame | None = None) -> pd.DataFrame:
    if frame is not None:
        bars = bdata.H1Bars(bars.symbol, frame, bars.path, len(frame), 0, 0, "perturbed")
    daily, _ = bdata.daily_from_h1(bars)
    return bdata.symbol_table(daily, bars.symbol, horizons=HORIZONS).set_index("date")


def _feature_lists(t: pd.DataFrame, h: int) -> dict[str, list[str]]:
    """The model inputs, assembled as ml/benchmark/harness.py assembles them."""
    dc = sorted(c for c in t.columns if c.startswith("ndow_"))
    return {
        "run_vol x_all": bdata.VOL_X + dc,
        "run_vol x_har": bdata.HAR_X + dc,
        "run_bucket regime": bdata.regime_features(h),
        "run_bucket adverse": bdata.adverse_features(h),
        "run_bucket adverse har_x": ["sq_d", "sq_w", "sq_m"],
        "run_direction": [c for c in t.columns if c.startswith("dir_")],
    }


def _perturbations(bars: bdata.H1Bars, cut: pd.Timestamp) -> dict[str, pd.DataFrame]:
    """Ways to change ONLY the bars strictly after day ``cut`` (00:00 UTC of t+1)."""
    h = bars.frame
    after = h.index >= cut
    scaled = h.copy()
    scaled.loc[after] *= 2.5
    # day t+1 keeps 10 bars (below MIN_BARS_FX/CRYPTO): the session rule drops it
    t1 = (h.index >= cut) & (h.index < cut + pd.Timedelta(hours=14))
    thinned = h[~t1]
    truncated = h[~after]
    return {"scale": scaled, "thin_next_session": thinned, "truncate": truncated}


def _changed_at_or_before(base: pd.DataFrame, after: pd.DataFrame, t_date, cols) -> set[str]:
    """Columns whose value on any date <= t differs (NaN == NaN counts as equal)."""
    a = base.loc[base.index <= t_date, cols]
    b = after.reindex(a.index)[cols]
    same = (a == b) | (a.isna() & b.isna())
    return {c for c in cols if not bool(same[c].all())}


def _assert_causal(base, after, t_date, cols, label: str) -> None:
    moved = _changed_at_or_before(base, after, t_date, cols)
    assert not moved, f"{label}: future bars changed these model inputs at or before {t_date.date()}: {sorted(moved)}"


@pytest.fixture(scope="module", params=["EURUSD", "BTCUSD"])
def case(request):
    bars = _h1(request.param, seed=11 if request.param == "EURUSD" else 12)
    base = _table(bars)
    t_date = base.index[T_POS]
    cut = t_date + pd.Timedelta(days=1)
    pert = {name: _table(bars, f) for name, f in _perturbations(bars, cut).items()}
    return request.param, base, t_date, pert


def _non_ndow(cols: list[str]) -> list[str]:
    return [c for c in cols if not c.startswith("ndow_")]


@pytest.mark.parametrize("h", HORIZONS)
def test_value_features_ignore_every_change_after_t(case, h) -> None:
    sym, base, t_date, pert = case
    lists = _feature_lists(base, h)
    for name, cols in lists.items():
        cols = _non_ndow(cols)
        assert cols, f"{name} is empty — the check would be vacuous"
        populated = base.loc[t_date, cols]
        assert populated.notna().all(), (
            f"{sym} {name}: NaN at t, so equality proves nothing: {populated[populated.isna()]}"
        )
        for how, after in pert.items():
            _assert_causal(base, after, t_date, cols, f"{sym} h={h} {name} under {how}")


def test_each_perturbation_actually_changes_the_future(case) -> None:
    sym, base, t_date, pert = case
    nxt = base.index[T_POS + 1]
    for how, after in pert.items():
        if how == "scale":
            assert (
                after.loc[nxt, "lpark"] != base.loc[nxt, "lpark"] or after.loc[nxt, "ret_1"] != base.loc[nxt, "ret_1"]
            )
        else:
            assert nxt not in after.index, f"{how} did not remove day t+1"


@pytest.mark.parametrize("planted", ["y_vol1", "reg5_fwd", "adv5_D", "y_adv5", "fwdret1", "y_dir5"])
def test_a_planted_forward_column_is_caught(case, planted) -> None:
    """The checker is not vacuous: one label slipped into a feature list fails it."""
    sym, base, t_date, pert = case
    cols = _non_ndow(_feature_lists(base, 5)["run_bucket adverse"]) + [planted]
    caught = [how for how, after in pert.items() if planted in _changed_at_or_before(base, after, t_date, cols)]
    assert caught, f"{sym}: planting {planted} went unnoticed by every perturbation"


#: Columns that legitimately read the future — the targets and the HAR
#: baselines' regression targets. Pinned so a new forward column must be
#: classified here before it can exist.
FORWARD_LABELS = frozenset(
    {f"y_vol{h}" for h in HORIZONS}
    | {f"reg{h}_fwd" for h in HORIZONS}
    | {f"y_reg{h}" for h in HORIZONS}
    | {f"adv{h}_D" for h in HORIZONS}
    | {f"y_adv{h}" for h in HORIZONS}
    | {f"y_dir{h}" for h in HORIZONS}
    | {f"fwdret{h}" for h in HORIZONS}
)


def _forward_set(base, t_date, pert) -> set[str]:
    cols = [c for c in base.columns if c != "symbol"]
    out: set[str] = set()
    for after in pert.values():
        out |= _changed_at_or_before(base, after, t_date, cols)
    return out


def test_forward_looking_columns_are_exactly_the_labels_plus_ndow(case) -> None:
    sym, base, t_date, pert = case
    fwd = _forward_set(base, t_date, pert)
    ndow = {c for c in fwd if c.startswith("ndow_")}
    assert fwd - ndow == FORWARD_LABELS, (
        f"{sym}: unclassified forward columns {sorted(fwd - ndow - FORWARD_LABELS)}; "
        f"labels that no longer read the future {sorted(FORWARD_LABELS - (fwd - ndow))}"
    )


@pytest.mark.parametrize("h", HORIZONS)
def test_no_label_is_a_model_input(case, h) -> None:
    sym, base, t_date, pert = case
    for name, cols in _feature_lists(base, h).items():
        assert not FORWARD_LABELS & set(cols), f"{sym} {name} feeds a label to the model: {FORWARD_LABELS & set(cols)}"


@pytest.mark.xfail(
    strict=True,
    reason=(
        "LEAK (reported 2026-12-04, not fixed: changes committed benchmark inputs). "
        "ndow_* = weekday of the next row that survived daily_from_h1's session rule "
        "(ml/benchmark/data.py::symbol_table), and run_vol feeds it to har/hgb/ridge "
        "(ml/benchmark/harness.py::run_vol). "
        "Whether day t+1 survives depends on day t+1's bars, so thinning them flips "
        "ndow at t. Fix: weekday of the calendar-next session (t+1 day for crypto, "
        "next business day for FX); this marker then XPASSes and must be removed."
    ),
)
def test_ndow_is_fixed_by_bars_up_to_t(case) -> None:
    sym, base, t_date, pert = case
    ndow = [c for c in base.columns if c.startswith("ndow_")]
    assert ndow
    for how, after in pert.items():
        _assert_causal(base, after, t_date, ndow, f"{sym} ndow under {how}")
