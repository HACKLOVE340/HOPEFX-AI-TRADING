# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A cached price series must know, and say, how old it is.

`data/XAUUSD_40Y.csv` has been committed for a long time and the model predicts
on it happily — `advanced_oos_v1`, `fallback: False`, 222 features, a real
probability. What has been missing is a way to *reach* it that carries where the
data came from and when it ends.

Every existing reader loses that. `api/trading.py` opens the same file inline
for charts, `backtesting/cli_runner.py` has its own `load_ohlcv_csv`, and
neither returns an as-of date. A caller gets a DataFrame that looks exactly like
a live one.

That is the hazard this module exists to close, and it is the defect family this
repository keeps finding: **a stale value presented as a current one**. The
committed series ends months before today. Anything that renders it as the live
price, or lets it satisfy a freshness check, is fabricating a market.

So `load_cached_daily()` returns a `CachedSeries` — frame plus `source`,
`as_of`, `age_days`, `is_stale` — and never a bare DataFrame. The provenance
travels with the data instead of being something the caller is trusted to
remember.

Deliberately NOT done: this is not wired into the live inference path. Cached
history reaching `size_order()` through the data-quality gate would undo
MASTER_OUTSTANDING §E12 — the gate refuses when quality is unmeasured, and a
CSV has no tick confidence to measure. Offline prediction is an explicit
caller's choice, not a silent fallback.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def series():
    from ml.cached_series import load_cached_daily

    return load_cached_daily("XAUUSD")


@pytest.fixture(scope="module")
def raw_series():
    """The raw 40Y file, named explicitly.

    The default loader now prefers `data/frozen/XAUUSD_40Y_frozen.csv` (the cleaned,
    digested copy every benchmark was measured against). The integrity and import
    tests below are about the RAW file -- the one with 441 impossible bars and an
    import log -- so they name it rather than relying on which file the default
    happens to pick. Pointing them at the default would have made "0 malformed"
    read as "the check stopped working" when it actually means "the frozen file
    is clean", which is the opposite of what the assertion is for.
    """
    from ml.cached_series import load_cached_daily

    return load_cached_daily("XAUUSD", filename="XAUUSD_40Y.csv")


class TestTheDefaultIsTheFrozenArtifact:
    """`load_cached_daily("XAUUSD")` serves the frozen, digested dataset first.

    A retrain that silently fell back to the raw file would produce a model that
    nobody could compare to the recorded benchmarks, so the default is pinned to
    the exact bytes its manifest records.
    """

    def test_the_default_source_is_the_frozen_file(self, series) -> None:
        assert series.source == ROOT / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"

    def test_the_frozen_bytes_match_their_manifest(self, series) -> None:
        import hashlib
        import json

        manifest = json.loads(
            (ROOT / "data" / "frozen" / "XAUUSD_40Y_frozen.manifest.json").read_text(encoding="utf-8")
        )
        assert hashlib.sha256(series.source.read_bytes()).hexdigest() == manifest["sha256"]
        assert len(series.frame) == manifest["rows_frozen"]

    def test_the_frozen_file_carries_no_impossible_bars(self, series) -> None:
        assert series.integrity.bars == len(series.frame)
        assert series.integrity.malformed == 0
        assert series.integrity.non_finite == 0


class TestItLoadsTheCommittedSeries:
    def test_returns_daily_ohlcv_bars(self, series) -> None:
        assert isinstance(series.frame, pd.DataFrame)
        assert list(series.frame.columns) == ["open", "high", "low", "close", "volume"]
        assert len(series.frame) > 1000, "the 40Y file should carry thousands of daily bars"

    def test_index_is_tz_aware_ascending_and_unique(self, series) -> None:
        idx = series.frame.index
        assert isinstance(idx, pd.DatetimeIndex)
        assert idx.tz is not None, "a naive index invites the timezone bugs this repo already fixed once"
        assert idx.is_monotonic_increasing
        assert idx.is_unique

    def test_prices_are_positive(self, series) -> None:
        assert (series.frame["close"] > 0).all()


class TestItMeasuresIntegrityRatherThanAssumingIt:
    """The committed 40Y file is not clean, and the loader must say so.

    Writing `assert (high >= low).all()` here failed, and the failure was the
    data, not the test: 441 of 6415 bars in XAUUSD_40Y.csv carry impossible
    OHLC — one with high < low outright, plus 236 where high is below open or
    close and 227 where low is above them. All of them sit before 2020 (416 in
    the 2000s, 25 in the 2010s) and none in the recent window the model
    predicts on, but that file is the primary source: api/trading.py prefers it
    for charts and scripts/build_50y_data.py calls it "highest quality 2000+".
    Every rolling high/low, ATR and true-range feature over an affected window
    is wrong.

    Silently repairing or dropping those bars would be inventing prices. So the
    loader counts them and hands the count to the caller, and the decision about
    what to do with a 25-year series that is 6.9% malformed stays with the owner.
    """

    def test_integrity_is_reported(self, raw_series) -> None:
        rep = raw_series.integrity
        assert rep.bars == len(raw_series.frame)
        assert rep.malformed > 0, (
            "XAUUSD_40Y.csv has known-bad OHLC bars; a report of zero means the "
            "check stopped working, not that the data got better"
        )

    def test_the_report_breaks_the_violations_down(self, raw_series) -> None:
        rep = raw_series.integrity
        assert rep.high_below_low >= 1
        assert rep.high_below_body >= 1
        assert rep.low_above_body >= 1
        assert rep.malformed <= rep.high_below_low + rep.high_below_body + rep.low_above_body

    def test_a_clean_file_reports_clean(self) -> None:
        # The 5Y and 2Y extracts have no violations. If this ever fails, the
        # check has become over-eager rather than the data having decayed.
        from ml.cached_series import load_cached_daily

        assert load_cached_daily("XAUUSD", filename="XAUUSD_5Y.csv").integrity.malformed == 0

    def test_describe_names_the_problem_when_there_is_one(self, raw_series) -> None:
        assert "malformed" in raw_series.describe().lower()

    def test_describe_stays_quiet_when_the_data_is_clean(self) -> None:
        from ml.cached_series import load_cached_daily

        assert "malformed" not in load_cached_daily("XAUUSD", filename="XAUUSD_5Y.csv").describe().lower()

    def test_column_case_differences_between_files_are_absorbed(self) -> None:
        # XAUUSD_2Y.csv uses "date"; XAUUSD_5Y.csv and _40Y.csv use "Date", and
        # their column order differs too. A caller should not have to know.
        from ml.cached_series import load_cached_daily

        for name in ("XAUUSD_2Y.csv", "XAUUSD_5Y.csv", "XAUUSD_40Y.csv"):
            s = load_cached_daily("XAUUSD", filename=name)
            assert list(s.frame.columns) == ["open", "high", "low", "close", "volume"], name


class TestItCarriesItsProvenance:
    def test_names_the_file_it_came_from(self, series) -> None:
        assert series.source.name.endswith(".csv")
        assert series.source.exists()

    def test_as_of_is_the_last_bar_not_now(self, series) -> None:
        # The whole point. `as_of` must describe the DATA, never the read.
        assert series.as_of == series.frame.index[-1]
        assert series.as_of < dt.datetime.now(dt.timezone.utc), "as_of is in the future"

    def test_age_is_measured_from_the_last_bar(self, series) -> None:
        expected = (dt.datetime.now(dt.timezone.utc) - series.as_of).days
        assert abs(series.age_days - expected) <= 1

    def test_the_committed_series_reports_itself_stale(self) -> None:
        """A loader that called the 5Y extract fresh would be the bug.

        This used to assert it of the 40Y file, which ended in March. The
        history was refreshed on 2026-11-05 — 187 bars appended, newest bar
        2026-10-30 — so that file is now six days old and the assertion moved to
        an extract that is genuinely old. Moving it is the honest correction;
        deleting it would have removed the check the refresh made inconvenient.
        """
        from ml.cached_series import load_cached_daily

        old = load_cached_daily("XAUUSD", filename="XAUUSD_5Y.csv")
        assert old.age_days > 30
        assert old.is_stale is True

    def test_the_refreshed_series_still_reports_its_own_age(self, raw_series) -> None:
        """Fresh history is not the same as current history.

        The 40Y file now ends 2026-10-30, which is still older than the default
        three-day budget, so `is_stale` stays True — and it says *why* it is as
        new as it is, from the import record rather than from its mtime.
        """
        series = raw_series
        assert series.age_days < 30, "the import on 2026-11-05 should have brought this file inside a month"
        assert series.is_stale is True, "six days old is stale under a three-day budget"
        described = series.describe()
        assert "imported:" in described, "a file whose bars were appended must say so"

    def test_a_list_shaped_sidecar_is_read_not_crashed(self, tmp_path) -> None:
        """The sidecar has two writers and they disagree about its shape.

        `scripts/import_price_history.py` appends a list of import records;
        `scripts/clamp_ohlc.py` writes a single object. `describe()` assumed the
        object and raised AttributeError on the committed file — the one caller
        who asks what happened to the data got a traceback.
        """
        import json

        from ml.cached_series import load_cached_daily

        source = ROOT / "data" / "XAUUSD_5Y.csv"
        copy = tmp_path / "XAUUSD_5Y.csv"
        copy.write_bytes(source.read_bytes())
        (tmp_path / "XAUUSD_5Y.provenance.json").write_text(
            json.dumps(
                [
                    {"imported_at": "2026-11-01T00:00:00+00:00", "bars_added": 0},
                    {"imported_at": "2026-11-05T02:52:46+00:00", "bars_added": 187},
                ]
            ),
            encoding="utf-8",
        )
        loaded = load_cached_daily("XAUUSD", filename=str(copy))
        described = loaded.describe()
        assert "imported: 187 bar(s) appended 2026-11-05" in described
        assert loaded.repaired is False, "an import log is not a repair record"

    def test_staleness_budget_is_explicit(self, series) -> None:
        assert series.is_stale_beyond(dt.timedelta(days=1)) is True
        assert series.is_stale_beyond(dt.timedelta(days=100_000)) is False

    def test_it_describes_itself_in_one_line(self, series) -> None:
        d = series.describe()
        assert "XAUUSD" in d
        assert str(series.as_of.date()) in d
        assert "cached" in d.lower(), "the description must not read like live data"


class TestItRefusesRatherThanGuesses:
    def test_a_missing_file_raises_and_names_it(self) -> None:
        from ml.cached_series import load_cached_daily

        with pytest.raises(FileNotFoundError) as exc:
            load_cached_daily("XAUUSD", filename="no_such_series.csv")
        assert "no_such_series.csv" in str(exc.value)

    def test_an_unknown_symbol_raises(self) -> None:
        from ml.cached_series import load_cached_daily

        with pytest.raises((FileNotFoundError, KeyError, ValueError)):
            load_cached_daily("NOT_A_SYMBOL")


class TestTheModelCanPredictOnIt:
    """The point of the exercise: the AI produces a real decision offline."""

    @pytest.mark.slow
    @pytest.mark.xfail(
        strict=True,
        reason=(
            "the committed model was built on feature set 1; this code produces feature set 2 "
            "(removed inst_poc/inst_vah/inst_val, redefined breakout/swing/ri features). "
            "FeatureSetMismatchError refuses it as designed. Needs a retrain (register §3.19)."
        ),
    )
    def test_inference_engine_serves_a_real_prediction(self, series) -> None:
        from ml.inference_engine import get_inference_engine

        out = get_inference_engine().predict(series.frame.tail(400), symbol="XAU_USD")
        assert out["fallback"] is False, f"the model abstained: {out.get('reason')!r}"
        assert out["model_version"] != "fallback"
        assert 0.0 <= out["probability"] <= 1.0
