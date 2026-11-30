"""The benchmark never reads the frozen test split (Gate C not approved, 2026-11-24)."""

from __future__ import annotations

import datetime as dt
import inspect
from pathlib import Path

import pandas as pd
import pytest

from ml.benchmark import data as bdata
from ml.benchmark.harness import BenchmarkSpec, run_benchmark
from tests.unit.ml_benchmark_synthetic import SENTINEL_PRICE, write_h1

REPO = Path(__file__).resolve().parents[2]
START, END = dt.date(2021, 6, 1), dt.date(2024, 12, 31)
SMALL = {"min_train": 200, "block_dates": 10, "n_boot": 200, "pooled": False}


@pytest.fixture(autouse=True, scope="module")
def _one_openmp_thread():
    """Fit the benchmark models on one OpenMP thread.

    Test speed only: the harness code, data and assertions are unchanged. With
    the default thread count, HistGradientBoosting's OpenMP workers contend for
    the CPU on a loaded host, and under the coverage gate's tracer this module
    exceeded the 120 s per-test limit (measured 2026-11-30: 61 s -> 28 s for
    the gate's 64-test set on one thread; it timed out at load average 6).
    """
    from threadpoolctl import threadpool_limits

    with threadpool_limits(limits=1, user_api="openmp"):
        yield


def test_the_cutoff_is_a_fixed_constant_not_derived_from_the_data() -> None:
    assert dt.date(2024, 7, 10) == bdata.FROZEN_TEST_START


def test_default_load_drops_every_bar_on_or_after_the_cutoff(tmp_path: Path) -> None:
    path = write_h1(tmp_path, "EURUSD", start=START, end=END, poison_after_cutoff=True)
    raw = pd.read_csv(path)
    after = int((raw["timestamp"] >= pd.Timestamp(bdata.FROZEN_TEST_START, tz="UTC").value // 1_000_000).sum())
    assert after > 0  # the fixture really spans the cutoff
    bars = bdata.load_h1("EURUSD", raw_dir=tmp_path)
    assert bars.frame.index.max() < pd.Timestamp(bdata.FROZEN_TEST_START, tz="UTC")
    assert bars.rows_dropped_frozen == after
    assert bars.frame["close"].max() < SENTINEL_PRICE


@pytest.mark.parametrize("approval", [None, "", "  ", "claude-agent", "ci-runner", "system"])
def test_reading_past_the_cutoff_is_refused_without_a_human_owner_flag(tmp_path: Path, approval) -> None:
    write_h1(tmp_path, "EURUSD", start=START, end=END)
    with pytest.raises(bdata.FrozenTestSplitRefused):
        bdata.load_h1("EURUSD", raw_dir=tmp_path, end=dt.date(2025, 1, 1), owner_gate_c_approval=approval)


def test_the_owner_flag_is_the_only_way_past_the_cutoff(tmp_path: Path) -> None:
    write_h1(tmp_path, "EURUSD", start=START, end=END, poison_after_cutoff=True)
    bars = bdata.load_h1("EURUSD", raw_dir=tmp_path, end=dt.date(2025, 1, 1), owner_gate_c_approval="owner name")
    assert bars.frame["close"].max() == SENTINEL_PRICE  # proves the default path really excluded them


def test_neither_the_harness_nor_the_runner_can_forward_the_owner_flag() -> None:
    params = inspect.signature(run_benchmark).parameters
    assert "owner_gate_c_approval" not in params
    assert "end" not in params
    harness_src = (REPO / "ml/benchmark/harness.py").read_text(encoding="utf-8")
    runner_src = (REPO / "scripts/ml_benchmark.py").read_text(encoding="utf-8")
    assert "owner_gate_c_approval" not in harness_src
    assert "owner_gate_c_approval" not in runner_src


def test_poisoned_frozen_bars_change_no_number_in_the_report(tmp_path: Path) -> None:
    clean, poisoned = tmp_path / "clean", tmp_path / "poisoned"
    write_h1(clean, "EURUSD", start=START, end=bdata.FROZEN_TEST_START - dt.timedelta(days=1), seed=3)
    write_h1(poisoned, "EURUSD", start=START, end=END, seed=3, poison_after_cutoff=True)
    # The poisoned file shares every pre-cutoff bar with the clean one.
    a = pd.read_csv(clean / "EURUSD_H1_raw.csv")
    b = pd.read_csv(poisoned / "EURUSD_H1_raw.csv")
    pd.testing.assert_frame_equal(a, b.iloc[: len(a)])
    spec = BenchmarkSpec(symbols=("EURUSD",), targets={"vol": (1,), "regime": (5,)}, **SMALL)
    ra = run_benchmark(spec, raw_dir=clean)
    rb = run_benchmark(spec, raw_dir=poisoned)
    assert ra["frozen_test_read"] is False and rb["frozen_test_read"] is False
    assert rb["data"]["EURUSD"]["h1_rows_dropped_frozen_test"] > 0
    assert ra["trials"] == rb["trials"]
    for t in ra["trials"]:
        if t.get("oos_end"):
            assert t["oos_end"] < bdata.FROZEN_TEST_START.isoformat()
