# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Behavioral unit tests for data_layer/feeds/macro/cftc_cot.py."""

from __future__ import annotations

import io
import zipfile
from datetime import timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest

import data_layer.feeds.macro.cftc_cot as cot_mod
from data_layer.feeds.macro.cftc_cot import CFTCCOTFeed

UTC = timezone.utc


def _zip_bytes(csv_text: str, filename: str = "f_year.txt") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(filename, csv_text)
    return buf.getvalue()


class _FakeResponse:
    def __init__(self, status: int, body: bytes = b"") -> None:
        self.status = status
        self._body = body

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")

    async def read(self) -> bytes:
        return self._body

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


class _FakeSession:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.closed = False
        self.urls: list[str] = []

    def get(self, url: str) -> _FakeResponse:
        self.urls.append(url)
        nxt = self._responses.pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        return nxt  # type: ignore[return-value]

    async def close(self) -> None:
        self.closed = True


class TestCFTCOfflineWarned:
    def test_offline_warned_flag_exists(self):
        """cftc_cot module must have a module-level _offline_warned flag."""
        assert hasattr(cot_mod, "_offline_warned"), "cftc_cot must have a module-level _offline_warned flag"
        assert isinstance(cot_mod._offline_warned, bool)

    def test_there_is_no_neutral_series_to_inject(self):
        """An outage injects nothing (2026-12-13): the zero-valued fallback is gone."""
        assert not hasattr(CFTCCOTFeed(), "_neutral_series")


class TestCFTCCOTFeedParsingAndCache:
    def test_filter_gold_by_code_and_name_fallback_and_empty(self):
        feed = CFTCCOTFeed()
        df_code = pd.DataFrame(
            {
                "CFTC_Contract_MarketCode": ["088691", "099999"],
                "Market_and_Exchange_Names": ["GOLD - COMEX", "SILVER - COMEX"],
                "As_of_Date_In_Form_YYMMDD": ["240102", "240102"],
                "Open_Interest_All": [500000, 100000],
                "Lev_Money_Positions_Long_All": [120000, 10000],
                "Lev_Money_Positions_Short_All": [40000, 5000],
                "Comm_Positions_Long_All": [80000, 20000],
                "Comm_Positions_Short_All": [150000, 30000],
            }
        )
        filtered = feed._filter_gold(df_code)
        assert len(filtered) == 1
        assert filtered.iloc[0]["open_interest"] == 500000
        assert filtered["date"].dt.tz is not None

        df_name = pd.DataFrame(
            {
                "CFTC_Contract_MarketCode": ["UNKNOWN"],
                "Market_and_Exchange_Names": ["GOLD - COMMODITY EXCHANGE INC."],
                "As_of_Date_In_Form_YYMMDD": ["240109"],
                "Open_Interest_All": [400000],
            }
        )
        by_name = feed._filter_gold(df_name)
        assert len(by_name) == 1

        df_none = pd.DataFrame(
            {
                "CFTC_Contract_MarketCode": ["999999"],
                "Market_and_Exchange_Names": ["WHEAT - CBOT"],
                "As_of_Date_In_Form_YYMMDD": ["240109"],
            }
        )
        assert feed._filter_gold(df_none).empty

    def test_compute_series_handles_complete_partial_zero_oi_and_empty(self):
        feed = CFTCCOTFeed()
        assert feed._compute_series(pd.DataFrame()) == {}
        assert feed._compute_series(pd.DataFrame({"open_interest": [100]})) == {}

        dates = pd.to_datetime(["2024-01-02", "2024-01-09"], utc=True)
        raw = pd.DataFrame(
            {
                "date": dates,
                "open_interest": [1000.0, 0.0],
                "large_spec_long": [300.0, 350.0],
                "large_spec_short": [100.0, 150.0],
                "comm_long": [200.0, 220.0],
                "comm_short": [400.0, 420.0],
            }
        )
        series = feed._compute_series(raw)
        assert set(series.keys()) == {"cot_net_spec", "cot_net_spec_pct", "cot_comm_net", "cot_open_interest"}
        assert pytest.approx(series["cot_net_spec"].iloc[0]) == 200.0
        # Zero open interest week must be omitted rather than 0.0
        assert len(series["cot_net_spec_pct"]) == 1
        assert pytest.approx(series["cot_net_spec_pct"].iloc[0]) == 0.2

    def test_save_and_load_csv_cache_and_macro_store_injection(self, tmp_path, monkeypatch):
        monkeypatch.setattr(cot_mod, "_CACHE_DIR", tmp_path)
        feed = CFTCCOTFeed()
        dates = pd.to_datetime(["2024-01-02", "2024-01-09"], utc=True)
        series_dict = {
            "cot_net_spec": pd.Series([1500.0, 1800.0], index=dates, name="cot_net_spec"),
            "cot_open_interest": pd.Series([500000.0, 510000.0], index=dates, name="cot_open_interest"),
            "empty_series": pd.Series(dtype=float, index=pd.DatetimeIndex([], tz=UTC)),
        }

        fake_store = MagicMock()
        fake_store._series = {}
        with patch("ml.macro_store.macro_store", fake_store):
            feed._inject_into_macro_store(series_dict)
        assert "cot_net_spec" in fake_store._series
        assert "empty_series" not in fake_store._series

        feed._save_csv(series_dict)
        loaded = feed._load_from_cache()
        assert "cot_net_spec" in loaded
        assert len(loaded["cot_net_spec"]) == 2

        # Corrupt CSV is logged and skipped cleanly
        (tmp_path / "cot_comm_net.csv").write_text("bad,header\nnotadate,abc\n", encoding="utf-8")
        loaded_with_corrupt = feed._load_from_cache()
        assert "cot_comm_net" not in loaded_with_corrupt

        # Save error path is caught without raising
        with patch.object(pd.DataFrame, "to_csv", side_effect=OSError("disk full")):
            feed._save_csv({"cot_net_spec": series_dict["cot_net_spec"]})


class TestCFTCCOTFeedAsyncLifecycle:
    async def test_download_year_success_404_empty_zip_and_retry(self, monkeypatch):
        monkeypatch.setattr("asyncio.sleep", AsyncMock())
        csv_body = (
            "CFTC_Contract_MarketCode,Market_and_Exchange_Names,As_of_Date_In_Form_YYMMDD,"
            "Open_Interest_All,Lev_Money_Positions_Long_All,Lev_Money_Positions_Short_All\n"
            "088691,GOLD - COMEX,240102,500000,120000,40000\n"
        )
        ok_zip = _zip_bytes(csv_body)
        no_txt_zip = _zip_bytes("ignored", filename="readme.md")

        session = _FakeSession(
            [
                _FakeResponse(404),
                _FakeResponse(200, no_txt_zip),
                ConnectionError("transient"),
                _FakeResponse(200, ok_zip),
                ConnectionError("fail-1"),
                ConnectionError("fail-2"),
            ]
        )
        feed = CFTCCOTFeed()
        feed._session = session  # type: ignore[assignment]

        assert (await feed._download_year(2024, retries=0)).empty
        assert (await feed._download_year(2024, retries=0)).empty
        df_retried = await feed._download_year(2024, retries=1)
        assert len(df_retried) == 1
        assert (await feed._download_year(2024, retries=1)).empty
        await feed.close()
        assert session.closed is True

    async def test_fetch_and_inject_online_partial_cached_and_offline_paths(self, tmp_path, monkeypatch):
        monkeypatch.setattr(cot_mod, "_CACHE_DIR", tmp_path)
        monkeypatch.setattr(cot_mod, "_offline_warned", False)

        feed = CFTCCOTFeed()
        dates = pd.to_datetime(["2024-01-02"], utc=True)
        sample_df = pd.DataFrame(
            {
                "date": dates,
                "open_interest": [500000.0],
                "large_spec_long": [120000.0],
                "large_spec_short": [40000.0],
                "comm_long": [90000.0],
                "comm_short": [160000.0],
            }
        )
        fake_store = MagicMock()
        fake_store._series = {}

        # Online success (plus 1 failed year branch)
        with (
            patch.object(feed, "_download_year", side_effect=[sample_df, pd.DataFrame()]),
            patch("ml.macro_store.macro_store", fake_store),
        ):
            counts = await feed.fetch_and_inject(years=2)
        assert counts["cot_net_spec"] == 1
        assert feed.health()["last_fetch"] is not None

        # Offline -> loads cached CSV saved above
        with (
            patch.object(feed, "_download_year", return_value=pd.DataFrame()),
            patch("ml.macro_store.macro_store", fake_store),
        ):
            cached_counts = await feed.fetch_and_inject(years=1)
        assert cached_counts["cot_net_spec"] == 1

        # Remove cached CSVs -> offline without cache returns {} and sets _offline_warned
        for p in tmp_path.glob("*.csv"):
            p.unlink()
        with patch.object(feed, "_download_year", return_value=pd.DataFrame()):
            assert await feed.fetch_and_inject(years=1) == {}
            assert cot_mod._offline_warned is True
            # Second call hits suppressed-warning debug branch
            assert await feed.fetch_and_inject(years=1) == {}

    async def test_start_stop_and_weekly_refresh_loop_one_iteration(self, monkeypatch):
        feed = CFTCCOTFeed()

        async def _fake_sleep(_seconds: float) -> None:
            feed._running = False

        monkeypatch.setattr("asyncio.sleep", _fake_sleep)
        with (
            patch.object(feed, "fetch_and_inject", AsyncMock(return_value={})) as mock_fetch,
            patch.object(feed, "close", AsyncMock()) as mock_close,
        ):
            await feed.start()
            assert feed._task is not None
            await feed._task
            assert mock_fetch.await_count >= 1
            await feed.stop()
            mock_close.assert_awaited_once()
